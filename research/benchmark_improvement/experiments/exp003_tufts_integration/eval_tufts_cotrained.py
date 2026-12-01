"""
DentaVision AI — Experiment EXP-003: Evaluation of Tufts Co-Trained Model
========================================================================
Evaluates the trained checkpoint from EXP-003 on the exact 100 independent
test radiographs (1,369 ground truth lesions) under standard 640px native tiling
at both WBF IoU=0.40 and WBF IoU=0.30.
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
MODEL_PATH = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp003_tufts_integration/runs/exp003_yolo11m_tufts_cotrain/weights/best.pt"
OUTPUT_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp003_tufts_integration/results"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}

TILE_SIZE = 640
STRIDE = 448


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


def main():
    print("=" * 85)
    print(" 🔬 EVALUATION: EXP-003 TUFTS CO-TRAINED MODEL ON 100 TEST RADIOGRAPHS")
    print("=" * 85)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if not MODEL_PATH.exists():
        print(f"❌ Error: Model weights not found at {MODEL_PATH}")
        return

    model = YOLO(str(MODEL_PATH))
    test_images = sorted(list(TEST_IMAGES.glob("*.jpg")) + list(TEST_IMAGES.glob("*.png")))
    print(f" Evaluating Checkpoint: {MODEL_PATH.name}")
    print(f" Test Set Size: {len(test_images)} radiographs")

    all_gts = []
    raw_dets_per_img = []
    t0 = time.time()

    for img_idx, img_path in enumerate(test_images):
        img = cv2.imread(str(img_path))
        h, w = img.shape[:2]
        all_gts.append(parse_labels(TEST_LABELS / f"{img_path.stem}.txt", w, h))

        tiles = generate_tiles(w, h, stride=STRIDE)
        img_raw_dets = []

        for tx1, ty1, tx2, ty2 in tiles:
            tile_img = img[ty1:ty2, tx1:tx2]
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
                        img_raw_dets.append((cls_id, conf, x1_orig, y1_orig, x2_orig, y2_orig))

        raw_dets_per_img.append(img_raw_dets)
        if (img_idx + 1) % 50 == 0:
            print(f"   Inference [{img_idx+1}/{len(test_images)}]")

    elapsed = time.time() - t0

    # Evaluate at both WBF thresholds
    eval_results = {}
    for wbf_thresh in [0.40, 0.30]:
        all_preds = [weighted_box_fusion(dets, iou_thresh=wbf_thresh) for dets in raw_dets_per_img]
        res50 = evaluate_detections(all_preds, all_gts, iou_thresh=0.5)
        valid_classes = [c for c, m in res50.items() if m['n_gt'] > 0]
        mP = float(np.mean([res50[c]['P'] for c in valid_classes]))
        mR = float(np.mean([res50[c]['R'] for c in valid_classes]))
        mF1 = float(2 * mP * mR / (mP + mR)) if (mP + mR) > 0 else 0
        mAP50 = float(np.mean([res50[c]['AP'] for c in valid_classes]))

        eval_results[f"wbf_{int(wbf_thresh*100)}"] = {
            'wbf_iou': wbf_thresh,
            'mAP50': mAP50,
            'precision': mP,
            'recall': mR,
            'f1': mF1,
            'class_breakdown': {CLASS_NAMES[c]: res50[c] for c in sorted(CLASS_NAMES.keys())}
        }

    out_file = OUTPUT_DIR / "exp003_eval_results.json"
    with open(out_file, "w") as f:
        json.dump(eval_results, f, indent=2)

    print("\n" + "=" * 90)
    print(" 📊 EXP-003 EVALUATION SUMMARY (COMPARED TO BASELINE)")
    print("=" * 90)
    print(f" {'Model / Config':<35s} {'mAP@50':>10s} {'Precision':>11s} {'Recall':>9s} {'F1-Score':>9s}")
    print(f" {'-'*35} {'-'*10} {'-'*11} {'-'*9} {'-'*9}")
    print(f" {'EXP-000_BASELINE (Gold WBF 0.40)':<35s} {'51.38%':>10s} {'55.99%':>11s} {'60.22%':>9s} {'58.03%':>9s}")
    print(f" {'EXP-002_BEST (Gold WBF 0.30)':<35s} {'52.93%':>10s} {'58.99%':>11s} {'60.58%':>9s} {'59.77%':>9s}")

    for k, v in eval_results.items():
        name = f"EXP-003 Tufts Co-Train ({k})"
        print(f" {name:<35s} {v['mAP50']*100:9.2f}% {v['precision']*100:10.2f}% {v['recall']*100:8.2f}% {v['f1']*100:8.2f}%")
    print("=" * 90)
    print(f"Results saved to: {out_file}")


if __name__ == "__main__":
    main()
