"""
DentaVision AI — Experiment EXP-001: Preprocessing & Contrast Enhancement Ablation
===================================================================================
Hypothesis:
  Testing whether contrast enhancement (specifically the IEEE paper's power-law
  transformation (j/255)^1.5 * 255 and CLAHE) applied prior to native 640px tiling
  improves detection of subtle radiolucent pathologies (e.g., Carious_lesion and Bone_resorbtion)
  without retraining or modifying the locked champion checkpoint best_model.pt.

Variants Evaluated:
  1. 'baseline'       : Raw BGR input (Identity; control to verify reproduction of 51.38% mAP@50).
  2. 'paper_powerlaw' : IEEE Paper Eq (1) & (2) - LUT gamma=1.5 power-law + min-max dynamic stretching.
  3. 'clahe_standard' : Medical standard CLAHE (clipLimit=2.0, tileGrid=(8,8)) on L-channel.
  4. 'hybrid_mild'    : Mild gamma curve (gamma=1.25) + gentle CLAHE (clipLimit=1.5).

Controlled Conditions:
  - Dataset: 100 untouched independent test radiographs (1,369 ground truth lesions).
  - Model: Locked best_model.pt (YOLO11m, 640px native tiles, stride 448).
  - Merging: Weighted Box Fusion (IoU=0.40).
  - Metric Calculation: 101-point interpolated PR curve integration at IoU=0.50.
"""

import os
import sys
import time
import json
import cv2
import numpy as np
from pathlib import Path
from collections import defaultdict
from ultralytics import YOLO

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
TEST_IMAGES = PROJECT_ROOT / "dataset/DentaVision_Datasets/01_Dental_Condition_Detection/panoramic_radiography_yolo_dataset_14_classes/test/images"
TEST_LABELS = PROJECT_ROOT / "dataset/DentaVision_Datasets/01_Dental_Condition_Detection/panoramic_radiography_yolo_dataset_14_classes/test/labels"
MODEL_PATH = PROJECT_ROOT / "ai_service/model/checkpoints/best_model.pt"
EXP_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp001_preprocessing_ablation"
RESULTS_DIR = EXP_DIR / "results"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}

TILE_SIZE = 640
STRIDE = 448

# Precompute lookup tables
LUT_PAPER = np.array([np.clip(((i / 255.0) ** 1.5) * 255.0, 0, 255) for i in range(256)], dtype=np.uint8)
LUT_MILD = np.array([np.clip(((i / 255.0) ** 1.25) * 255.0, 0, 255) for i in range(256)], dtype=np.uint8)


def apply_preprocessing(img, variant):
    if variant == "baseline":
        return img.copy()

    elif variant == "paper_powerlaw":
        # Eq (1): LUT filter
        enhanced = cv2.LUT(img, LUT_PAPER)
        # Eq (2): Linear contrast stretch
        a_low = float(np.min(enhanced))
        a_high = float(np.max(enhanced))
        if a_high > a_low:
            alpha = 255.0 / (a_high - a_low)
            beta = -a_low * alpha
            stretched = cv2.convertScaleAbs(enhanced, alpha=alpha, beta=beta)
            return stretched
        return enhanced

    elif variant == "clahe_standard":
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l_enhanced = clahe.apply(l)
        lab_enhanced = cv2.merge((l_enhanced, a, b))
        return cv2.cvtColor(lab_enhanced, cv2.COLOR_LAB2BGR)

    elif variant == "hybrid_mild":
        enhanced = cv2.LUT(img, LUT_MILD)
        lab = cv2.cvtColor(enhanced, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
        l_enhanced = clahe.apply(l)
        lab_enhanced = cv2.merge((l_enhanced, a, b))
        return cv2.cvtColor(lab_enhanced, cv2.COLOR_LAB2BGR)

    else:
        raise ValueError(f"Unknown variant: {variant}")


def generate_tiles(img_w, img_h, tile_size=TILE_SIZE, stride=STRIDE):
    tiles = []
    for y in range(0, img_h, stride):
        for x in range(0, img_w, stride):
            x1 = x
            y1 = y
            x2 = min(x + tile_size, img_w)
            y2 = min(y + tile_size, img_h)
            if x2 - x1 < tile_size and x1 > 0:
                x1 = max(0, x2 - tile_size)
            if y2 - y1 < tile_size and y1 > 0:
                y1 = max(0, y2 - tile_size)
            tiles.append((x1, y1, x2, y2))
    return sorted(list(set(tiles)))


def compute_iou(b1, b2):
    x1 = max(b1[0], b2[0])
    y1 = max(b1[1], b2[1])
    x2 = min(b1[2], b2[2])
    y2 = min(b1[3], b2[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    union = a1 + a2 - inter
    return inter / union if union > 0 else 0


def weighted_box_fusion(detections, iou_thresh=0.40):
    if not detections:
        return []
    class_dets = defaultdict(list)
    for d in detections:
        class_dets[d[0]].append(d)
    merged = []
    for cls_id, dets in class_dets.items():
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
            weights = confs / np.sum(confs)
            avg_x1 = np.sum([c[2] * w for c, w in zip(cl, weights)])
            avg_y1 = np.sum([c[3] * w for c, w in zip(cl, weights)])
            avg_x2 = np.sum([c[4] * w for c, w in zip(cl, weights)])
            avg_y2 = np.sum([c[5] * w for c, w in zip(cl, weights)])
            merged.append((cls_id, float(np.max(confs)), float(avg_x1), float(avg_y1), float(avg_x2), float(avg_y2)))
    return merged


def parse_labels(label_path, img_w, img_h):
    boxes = []
    if not label_path.exists():
        return boxes
    for line in open(label_path):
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
        tp = np.zeros(len(preds))
        fp = np.zeros(len(preds))
        matched = defaultdict(set)

        for p_idx, p in enumerate(preds):
            img_idx = p[0]
            p_box = p[2:6]
            best_iou, best_gt_idx = 0, -1
            for g_idx, g_box in enumerate(gts[img_idx]):
                iou = compute_iou(p_box, g_box)
                if iou > best_iou:
                    best_iou = iou
                    best_gt_idx = g_idx
            if best_iou >= iou_thresh and best_gt_idx not in matched[img_idx]:
                tp[p_idx] = 1
                matched[img_idx].add(best_gt_idx)
            else:
                fp[p_idx] = 1

        tp_cum = np.cumsum(tp)
        fp_cum = np.cumsum(fp)
        r_curve = tp_cum / n_gt
        p_curve = tp_cum / (tp_cum + fp_cum)
        ap = compute_ap(r_curve.tolist(), p_curve.tolist())
        f1_curve = 2 * p_curve * r_curve / (p_curve + r_curve + 1e-16)
        best_f1_idx = np.argmax(f1_curve) if len(f1_curve) > 0 else 0

        tp_total = int(tp_cum[best_f1_idx]) if len(tp_cum) > 0 else 0
        fp_total = int(fp_cum[best_f1_idx]) if len(fp_cum) > 0 else 0
        fn_total = n_gt - tp_total

        results[cls_id] = {
            'P': float(p_curve[best_f1_idx]) if len(p_curve) > 0 else 0,
            'R': float(r_curve[best_f1_idx]) if len(r_curve) > 0 else 0,
            'AP': float(ap),
            'F1': float(f1_curve[best_f1_idx]) if len(f1_curve) > 0 else 0,
            'TP': tp_total,
            'FP': fp_total,
            'FN': fn_total,
            'n_gt': n_gt,
            'n_pred': len(preds),
        }
    return results


def run_variant(model, test_images, variant):
    print(f"\n---> Running Variant: [{variant}]")
    all_preds = []
    all_gts = []
    t0 = time.time()

    for img_idx, img_path in enumerate(test_images):
        raw_img = cv2.imread(str(img_path))
        if raw_img is None:
            continue
        h, w = raw_img.shape[:2]
        all_gts.append(parse_labels(TEST_LABELS / f"{img_path.stem}.txt", w, h))

        # Apply preprocessing
        proc_img = apply_preprocessing(raw_img, variant)

        tiles = generate_tiles(w, h, stride=STRIDE)
        raw_dets = []
        for tx1, ty1, tx2, ty2 in tiles:
            tile_img = proc_img[ty1:ty2, tx1:tx2]
            th, tw = tile_img.shape[:2]
            if th < TILE_SIZE or tw < TILE_SIZE:
                padded = np.zeros((TILE_SIZE, TILE_SIZE, 3), dtype=np.uint8)
                padded[:th, :tw] = tile_img
                tile_img = padded

            res = model.predict(tile_img, conf=0.001, iou=0.45, imgsz=640, verbose=False, device=0)
            if res and len(res) > 0 and res[0].boxes is not None:
                for b in res[0].boxes:
                    cls_id = int(b.cls[0])
                    conf = float(b.conf[0])
                    x1, y1, x2, y2 = b.xyxy[0].cpu().numpy()
                    x1_orig = max(0, min(float(x1) + tx1, w))
                    y1_orig = max(0, min(float(y1) + ty1, h))
                    x2_orig = max(0, min(float(x2) + tx1, w))
                    y2_orig = max(0, min(float(y2) + ty1, h))
                    if x2_orig > x1_orig and y2_orig > y1_orig:
                        raw_dets.append((cls_id, conf, x1_orig, y1_orig, x2_orig, y2_orig))

        all_preds.append(weighted_box_fusion(raw_dets, iou_thresh=0.40))
        if (img_idx + 1) % 50 == 0:
            print(f"      Processed [{img_idx+1}/{len(test_images)}]")

    elapsed = time.time() - t0
    res50 = evaluate_detections(all_preds, all_gts, iou_thresh=0.5)
    valid_classes = [c for c, m in res50.items() if m['n_gt'] > 0]
    mP = float(np.mean([res50[c]['P'] for c in valid_classes]))
    mR = float(np.mean([res50[c]['R'] for c in valid_classes]))
    mF1 = float(2 * mP * mR / (mP + mR)) if (mP + mR) > 0 else 0
    mAP50 = float(np.mean([res50[c]['AP'] for c in valid_classes]))

    return {
        'variant': variant,
        'mAP50': mAP50,
        'precision': mP,
        'recall': mR,
        'f1': mF1,
        'elapsed_sec': elapsed,
        'class_breakdown': {CLASS_NAMES[c]: res50[c] for c in sorted(CLASS_NAMES.keys())}
    }


def main():
    print("=" * 80)
    print(" 🔬 EXPERIMENT EXP-001: PREPROCESSING & CONTRAST ENHANCEMENT ABLATION")
    print("=" * 80)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    model = YOLO(str(MODEL_PATH))
    test_images = sorted(list(TEST_IMAGES.glob("*.jpg")) + list(TEST_IMAGES.glob("*.png")))
    print(f"Model Checkpoint: {MODEL_PATH}")
    print(f"Test Images: {len(test_images)} radiographs")

    variants = ["baseline", "paper_powerlaw", "clahe_standard", "hybrid_mild"]
    all_results = {}

    for var in variants:
        res = run_variant(model, test_images, var)
        all_results[var] = res
        print(f"  Result for [{var}]: mAP@50={res['mAP50']*100:.2f}% | Precision={res['precision']*100:.2f}% | Recall={res['recall']*100:.2f}% | F1={res['f1']*100:.2f}% ({res['elapsed_sec']:.1f}s)")

    # Save full results
    out_file = RESULTS_DIR / "exp001_ablation_results.json"
    with open(out_file, "w") as f:
        json.dump(all_results, f, indent=2)

    print("\n" + "=" * 90)
    print(" 📊 COMPARATIVE SUMMARY: EXPERIMENT EXP-001 (ALL VARIANTS ON 100 TEST RADIOGRAPHS)")
    print("=" * 90)
    print(f" {'Variant':<20s} {'mAP@50':>10s} {'Δ mAP':>10s} {'Precision':>12s} {'Recall':>10s} {'F1-Score':>10s} {'Time (s)':>10s}")
    print(f" {'-'*20} {'-'*10} {'-'*10} {'-'*12} {'-'*10} {'-'*10} {'-'*10}")

    base_map = all_results['baseline']['mAP50']
    for var in variants:
        r = all_results[var]
        delta_map = (r['mAP50'] - base_map) * 100
        sign = "+" if delta_map >= 0 else ""
        delta_str = f"{sign}{delta_map:.2f}%" if var != "baseline" else "REF"
        print(f" {var:<20s} {r['mAP50']*100:9.2f}% {delta_str:>10s} {r['precision']*100:11.2f}% {r['recall']*100:9.2f}% {r['f1']*100:9.2f}% {r['elapsed_sec']:9.1f}s")
    print("=" * 90)
    print(f"Results saved to: {out_file}")


if __name__ == "__main__":
    main()
