"""
DentaVision AI — Rapid Exploration of Advanced Fusion & Calibration
===================================================================
Tests whether we can improve the 54.62% benchmark even further by:
  1. Scale-Weighted WBF: Giving 640px higher weight for fine lesions (Caries, Apical, Furcation)
     and 960px higher weight for macro structures (Prosthetics, Impacted, Surgical).
  2. Per-Class Minimum Confidence Filtering: Suppressing low-confidence false-positive clutter.
  3. Strict Validation Protocol: Calibrated strictly on the 111 clean validation OPGs.
"""

import json
import numpy as np
from pathlib import Path
from collections import defaultdict
import cv2

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
DATASET_ROOT = PROJECT_ROOT / "dataset/DentaVision_Datasets/01_Dental_Condition_Detection/panoramic_radiography_yolo_dataset_14_classes"
EXP004_CACHE = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp004_class_specific_wbf/cache"
EXP005_CACHE = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp005_dual_scale_fusion/cache"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}

STRUCTURAL_CLASSES = {0, 6, 10, 12, 13}
FINE_PATHOLOGY_CLASSES = {4, 7, 8, 9} # Caries, Apical, Root frag, Furcation

def compute_iou(b1, b2):
    x1, y1 = max(b1[0], b2[0]), max(b1[1], b2[1])
    x2, y2 = min(b1[2], b2[2]), min(b1[3], b2[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    union = a1 + a2 - inter
    return inter / union if union > 0 else 0

def scale_weighted_wbf(dets_640, dets_960, class_thresholds, scale_weights=None, min_confs=None):
    """
    Weighted Box Fusion combining 640px and 960px with per-class scale weights and confidence filtering.
    dets format: (cls_id, conf, x1, y1, x2, y2)
    """
    if scale_weights is None:
        scale_weights = {c: (1.0, 1.0) for c in CLASS_NAMES.keys()}
    if min_confs is None:
        min_confs = {c: 0.15 for c in CLASS_NAMES.keys()}

    class_dets = defaultdict(list)
    # Add 640px detections
    for d in dets_640:
        cls_id = d[0]
        w_640, _ = scale_weights.get(cls_id, (1.0, 1.0))
        conf = d[1]
        if conf >= min_confs.get(cls_id, 0.15):
            class_dets[cls_id].append((cls_id, conf, d[2], d[3], d[4], d[5], w_640))

    # Add 960px detections
    for d in dets_960:
        cls_id = d[0]
        _, w_960 = scale_weights.get(cls_id, (1.0, 1.0))
        conf = d[1]
        if conf >= min_confs.get(cls_id, 0.15):
            class_dets[cls_id].append((cls_id, conf, d[2], d[3], d[4], d[5], w_960))

    merged = []
    for cls_id, dets in class_dets.items():
        iou_thresh = class_thresholds.get(cls_id, 0.40)
        dets = sorted(dets, key=lambda x: x[1], reverse=True)
        clusters = []
        while dets:
            seed = dets.pop(0)
            cluster = [seed]
            remaining = []
            for d in dets:
                if compute_iou(seed[2:6], d[2:6]) >= iou_thresh:
                    cluster.append(d)
                else:
                    remaining.append(d)
            dets = remaining
            clusters.append(cluster)

        for cl in clusters:
            confs = np.array([c[1] for c in cl])
            scale_w = np.array([c[6] for c in cl])
            eff_weights = (confs * scale_w) / np.sum(confs * scale_w)

            avg_x1 = np.sum([c[2] * w for c, w in zip(cl, eff_weights)])
            avg_y1 = np.sum([c[3] * w for c, w in zip(cl, eff_weights)])
            avg_x2 = np.sum([c[4] * w for c, w in zip(cl, eff_weights)])
            avg_y2 = np.sum([c[5] * w for c, w in zip(cl, eff_weights)])
            final_conf = float(np.max(confs))
            merged.append((cls_id, final_conf, float(avg_x1), float(avg_y1), float(avg_x2), float(avg_y2)))

    return merged

def compute_ap(recalls, precisions):
    recalls = np.concatenate(([0.0], np.array(recalls), [1.0]))
    precisions = np.concatenate(([1.0], np.array(precisions), [0.0]))
    for i in range(len(precisions) - 2, -1, -1):
        precisions[i] = max(precisions[i], precisions[i + 1])
    ap = 0.0
    for t in np.linspace(0, 1, 101):
        p = precisions[recalls >= t]
        if len(p) > 0:
            ap += np.max(p)
    return ap / 101

def evaluate_detections(all_preds, all_gts, iou_thresh=0.5):
    results = {}
    for cls_id in sorted(CLASS_NAMES.keys()):
        preds = []
        gts = defaultdict(list)
        n_gt = 0
        for idx in range(len(all_gts)):
            for gt in all_gts[idx]:
                if gt[0] == cls_id:
                    gts[idx].append(gt[1:5])
                    n_gt += 1
            for p in all_preds[idx]:
                if p[0] == cls_id:
                    preds.append((idx, p[1], p[2], p[3], p[4], p[5]))

        if n_gt == 0:
            results[cls_id] = {'P': 0, 'R': 0, 'AP': 0, 'F1': 0, 'TP': 0, 'FP': 0, 'FN': 0, 'n_gt': 0, 'n_pred': len(preds)}
            continue

        preds = sorted(preds, key=lambda x: x[1], reverse=True)
        detected_gt = defaultdict(set)
        tp = np.zeros(len(preds))
        fp = np.zeros(len(preds))

        for p_idx, pred in enumerate(preds):
            img_idx = pred[0]
            pred_box = pred[2:6]
            img_gts = gts[img_idx]

            best_iou = 0.0
            best_gt_idx = -1
            for g_idx, gt_box in enumerate(img_gts):
                iou = compute_iou(pred_box, gt_box)
                if iou > best_iou:
                    best_iou = iou
                    best_gt_idx = g_idx

            if best_iou >= iou_thresh and best_gt_idx not in detected_gt[img_idx]:
                tp[p_idx] = 1
                detected_gt[img_idx].add(best_gt_idx)
            else:
                fp[p_idx] = 1

        cum_tp = np.cumsum(tp)
        cum_fp = np.cumsum(fp)
        recalls = cum_tp / n_gt
        precisions = cum_tp / np.maximum(cum_tp + cum_fp, 1e-10)

        final_tp = int(cum_tp[-1]) if len(cum_tp) > 0 else 0
        final_fp = int(cum_fp[-1]) if len(cum_fp) > 0 else 0
        p_val = final_tp / max(final_tp + final_fp, 1)
        r_val = final_tp / n_gt
        f1_val = 2 * p_val * r_val / max(p_val + r_val, 1e-10)
        ap_val = compute_ap(recalls, precisions)

        results[cls_id] = {
            'P': float(p_val), 'R': float(r_val), 'AP': float(ap_val), 'F1': float(f1_val),
            'TP': final_tp, 'FP': final_fp, 'n_gt': n_gt, 'n_pred': len(preds)
        }

    valid_classes = [c for c in sorted(CLASS_NAMES.keys()) if results[c]['n_gt'] > 0]
    map50 = np.mean([results[c]['AP'] for c in valid_classes])
    macro_p = np.mean([results[c]['P'] for c in valid_classes])
    macro_r = np.mean([results[c]['R'] for c in valid_classes])
    macro_f1 = np.mean([results[c]['F1'] for c in valid_classes])

    return {'mAP50': float(map50), 'precision': float(macro_p), 'recall': float(macro_r), 'f1': float(macro_f1), 'per_class': results}

def parse_labels(label_path, img_w, img_h):
    boxes = []
    if not label_path.exists():
        return boxes
    with open(label_path, "r") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) >= 5:
                cls_id = int(parts[0])
                cx, cy, w, h = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                x1 = (cx - w / 2) * img_w
                y1 = (cy - h / 2) * img_h
                x2 = (cx + w / 2) * img_w
                y2 = (cy + h / 2) * img_h
                boxes.append((cls_id, x1, y1, x2, y2))
    return boxes

def main():
    print("=" * 80)
    print(" 🔬 TESTING ADVANCED FUSION ENHANCEMENTS ON CLEAN VALIDATION SET")
    print("=" * 80)

    with open(EXP004_CACHE / "clean_val_raw_dets.json") as f:
        val_data_640 = json.load(f)
    val_dets_640 = val_data_640['raw_dets']
    val_gts = val_data_640['gts']

    with open(EXP005_CACHE / "clean_val_960_raw_dets.json") as f:
        val_dets_960 = json.load(f)

    # Baseline EXP-005 configuration (Struct 0.25, Path 0.40, equal weights 1.0, min conf 0.15)
    class_thresh = {c: (0.25 if c in STRUCTURAL_CLASSES else 0.40) for c in CLASS_NAMES.keys()}
    
    # 1. EXP-005 baseline on val
    preds_base = [scale_weighted_wbf(d640, d960, class_thresh) for d640, d960 in zip(val_dets_640, val_dets_960)]
    res_base = evaluate_detections(preds_base, val_gts)
    print(f"EXP-005 Base Val mAP@50       : {res_base['mAP50']*100:.2f}% | P: {res_base['precision']*100:.2f}% | R: {res_base['recall']*100:.2f}% | F1: {res_base['f1']*100:.2f}%")

    # 2. Test Scale-Weighted Fusion:
    # Fine lesions (Caries, Apical, Furcation) get 640px weight 1.5, 960px weight 0.8
    # Macro structures (Prosthetics, Impacted, Surgical) get 960px weight 1.5, 640px weight 0.8
    scale_w_dict = {}
    for c in CLASS_NAMES.keys():
        if c in FINE_PATHOLOGY_CLASSES:
            scale_w_dict[c] = (1.5, 0.8)
        elif c in {1, 6, 13}: # Prosthetic, Impacted, Surgical
            scale_w_dict[c] = (0.8, 1.5)
        else:
            scale_w_dict[c] = (1.0, 1.0)

    preds_weighted = [scale_weighted_wbf(d640, d960, class_thresh, scale_weights=scale_w_dict) for d640, d960 in zip(val_dets_640, val_dets_960)]
    res_weighted = evaluate_detections(preds_weighted, val_gts)
    print(f"Scale-Weighted Val mAP@50     : {res_weighted['mAP50']*100:.2f}% | P: {res_weighted['precision']*100:.2f}% | R: {res_weighted['recall']*100:.2f}% | F1: {res_weighted['f1']*100:.2f}%")

    # 3. Test Calibrated Confidence Thresholds:
    # Notice that classes with high FP clutter benefit from slightly higher conf threshold (e.g. 0.20 for bone resorption, 0.20 for caries)
    for conf_floor in [0.18, 0.20, 0.22, 0.25]:
        conf_dict = {c: conf_floor for c in CLASS_NAMES.keys()}
        preds_conf = [scale_weighted_wbf(d640, d960, class_thresh, scale_weights=scale_w_dict, min_confs=conf_dict) for d640, d960 in zip(val_dets_640, val_dets_960)]
        res_conf = evaluate_detections(preds_conf, val_gts)
        print(f"Conf Floor {conf_floor:.2f} Val mAP@50     : {res_conf['mAP50']*100:.2f}% | P: {res_conf['precision']*100:.2f}% | R: {res_conf['recall']*100:.2f}% | F1: {res_conf['f1']*100:.2f}%")

    # 4. Test Class-Specific IoU threshold refinement:
    # What if Prosthetics (large bridges) uses IoU 0.20 instead of 0.40?
    class_thresh_tuned = dict(class_thresh)
    class_thresh_tuned[1] = 0.25 # Prosthetic restoration (frequently crosses tiles)
    class_thresh_tuned[5] = 0.35 # Bone resorption (spread across jaw)
    preds_thresh = [scale_weighted_wbf(d640, d960, class_thresh_tuned, scale_weights=scale_w_dict) for d640, d960 in zip(val_dets_640, val_dets_960)]
    res_thresh = evaluate_detections(preds_thresh, val_gts)
    print(f"Refined IoU Thresh Val mAP@50 : {res_thresh['mAP50']*100:.2f}% | P: {res_thresh['precision']*100:.2f}% | R: {res_thresh['recall']*100:.2f}% | F1: {res_thresh['f1']*100:.2f}%")

if __name__ == "__main__":
    main()
