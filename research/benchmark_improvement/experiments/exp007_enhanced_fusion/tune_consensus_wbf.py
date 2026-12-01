"""
Tune Consensus Filtering on Cached EXP-007 Validation Detections
"""
import json
import numpy as np
from pathlib import Path
from collections import defaultdict

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
DATASET_ROOT = PROJECT_ROOT / "dataset/DentaVision_Datasets/01_Dental_Condition_Detection/panoramic_radiography_yolo_dataset_14_classes"
EXP004_CACHE = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp004_class_specific_wbf/cache"
EXP005_CACHE = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp005_dual_scale_fusion/cache"
EXP007_CACHE = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp007_enhanced_fusion/cache"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}
STRUCTURAL_CLASSES = {0, 6, 10, 12, 13}

def compute_iou(b1, b2):
    x1, y1 = max(b1[0], b2[0]), max(b1[1], b2[1])
    x2, y2 = min(b1[2], b2[2]), min(b1[3], b2[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    union = a1 + a2 - inter
    return inter / union if union > 0 else 0

def consensus_wbf(detections, class_thresholds, min_cluster_size=1, min_single_conf=0.15, conf_factor=False):
    if not detections:
        return []
    class_dets = defaultdict(list)
    for d in detections:
        class_dets[d[0]].append(d)
        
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
            if len(cl) < min_cluster_size and cl[0][1] < min_single_conf:
                continue
            confs = np.array([c[1] for c in cl])
            weights = confs / np.sum(confs)
            avg_x1 = np.sum([c[2] * w for c, w in zip(cl, weights)])
            avg_y1 = np.sum([c[3] * w for c, w in zip(cl, weights)])
            avg_x2 = np.sum([c[4] * w for c, w in zip(cl, weights)])
            avg_y2 = np.sum([c[5] * w for c, w in zip(cl, weights)])
            
            if conf_factor:
                factor = min(1.0, 0.5 + 0.25 * len(cl))
                final_conf = float(np.max(confs) * factor)
            else:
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

    return {'mAP50': float(map50), 'precision': float(macro_p), 'recall': float(macro_r), 'f1': float(macro_f1)}

def main():
    with open(EXP004_CACHE / "clean_val_raw_dets.json") as f:
        val_data_640 = json.load(f)
    val_640_orig, val_gts = val_data_640['raw_dets'], val_data_640['gts']

    with open(EXP005_CACHE / "clean_val_960_raw_dets.json") as f:
        val_960_orig = json.load(f)

    with open(EXP007_CACHE / "clean_val_flip_pyramid.json") as f:
        flip_data = json.load(f)
    val_640_flip, val_960_flip = flip_data['dets_640_flip'], flip_data['dets_960_flip']

    val_pyramid_dets = [d1 + d2 + d3 + d4 for d1, d2, d3, d4 in zip(val_640_orig, val_640_flip, val_960_orig, val_960_flip)]
    th_winner = {c: 0.25 if c in STRUCTURAL_CLASSES else 0.40 for c in CLASS_NAMES}

    print("=" * 80)
    print(" TUNING CONSENSUS FILTERING ON CLEAN VALIDATION SET (111 OPGs)")
    print("=" * 80)

    # Test grid of consensus parameters
    for min_size in [1, 2]:
        for min_single in [0.15, 0.20, 0.25, 0.30]:
            for conf_factor in [False, True]:
                preds = [consensus_wbf(d, th_winner, min_cluster_size=min_size, min_single_conf=min_single, conf_factor=conf_factor) for d in val_pyramid_dets]
                res = evaluate_detections(preds, val_gts)
                avg_preds = np.mean([len(p) for p in preds])
                print(f"min_size={min_size} | min_single={min_single:.2f} | factor={conf_factor!s:<5} => Val mAP@50: {res['mAP50']*100:.2f}% | P: {res['precision']*100:.2f}% | R: {res['recall']*100:.2f}% | F1: {res['f1']*100:.2f}% | Boxes/img: {avg_preds:.1f}")

if __name__ == "__main__":
    main()
