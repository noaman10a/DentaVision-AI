"""
DentaVision AI — EXP-006: Evaluation and Elimination Benchmark
==============================================================
Evaluates the minority-boosted fine-tuned YOLO11m checkpoint
(research/benchmark_improvement/experiments/exp006_minority_boost/runs/exp006_minority_finetune/weights/best.pt)
on:
  1. Clean, uncontaminated validation set (111 OPGs, 1,434 GTs)
  2. Independent test benchmark (100 OPGs, 1,369 GTs)
Compares directly against EXP-005 Dual-Scale Fusion (54.62% mAP@50) to apply the user's rule:
"which one will give less result will be eliminated".
"""

import os
import sys
import time
import json
import hashlib
import cv2
import numpy as np
from pathlib import Path
from collections import defaultdict
from ultralytics import YOLO

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
DATASET_ROOT = PROJECT_ROOT / "dataset/DentaVision_Datasets/01_Dental_Condition_Detection/panoramic_radiography_yolo_dataset_14_classes"
EXP006_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp006_minority_boost"
CHECKPOINT_PATH = EXP006_DIR / "runs/exp006_minority_finetune/weights/best.pt"
RESULTS_DIR = EXP006_DIR / "results"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}

STRUCTURAL_CLASSES = {0, 6, 10, 12, 13}
PATHOLOGY_CLASSES = {1, 2, 3, 4, 5, 7, 8, 9, 11}

TILE_SIZE = 640
STRIDE = 448

def generate_tiles(img_w, img_h, tile_size=TILE_SIZE, stride=STRIDE):
    tiles = []
    for y in range(0, img_h, stride):
        for x in range(0, img_w, stride):
            x1, y1 = x, y
            x2, y2 = min(x + tile_size, img_w), min(y + tile_size, img_h)
            if x2 - x1 < tile_size and x1 > 0:
                x1 = max(0, x2 - tile_size)
            if y2 - y1 < tile_size and y1 > 0:
                y1 = max(0, y2 - tile_size)
            tiles.append((x1, y1, x2, y2))
    return sorted(list(set(tiles)))

def compute_iou(b1, b2):
    x1, y1 = max(b1[0], b2[0]), max(b1[1], b2[1])
    x2, y2 = min(b1[2], b2[2]), min(b1[3], b2[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    union = a1 + a2 - inter
    return inter / union if union > 0 else 0

def class_specific_wbf(detections, class_thresholds):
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
        final_fn = n_gt - final_tp
        p_val = final_tp / max(final_tp + final_fp, 1)
        r_val = final_tp / n_gt
        f1_val = 2 * p_val * r_val / max(p_val + r_val, 1e-10)
        ap_val = compute_ap(recalls, precisions)

        results[cls_id] = {
            'P': float(p_val), 'R': float(r_val), 'AP': float(ap_val), 'F1': float(f1_val),
            'TP': final_tp, 'FP': final_fp, 'FN': final_fn, 'n_gt': n_gt, 'n_pred': len(preds)
        }

    valid_classes = [c for c in sorted(CLASS_NAMES.keys()) if results[c]['n_gt'] > 0]
    map50 = np.mean([results[c]['AP'] for c in valid_classes])
    macro_p = np.mean([results[c]['P'] for c in valid_classes])
    macro_r = np.mean([results[c]['R'] for c in valid_classes])
    macro_f1 = np.mean([results[c]['F1'] for c in valid_classes])

    return {
        'mAP50': float(map50), 'precision': float(macro_p),
        'recall': float(macro_r), 'f1': float(macro_f1),
        'class_breakdown': {CLASS_NAMES[c]: results[c] for c in valid_classes}
    }

def get_clean_val_images():
    train_hashes = set()
    for p in (DATASET_ROOT / "train/images").glob("*.*"):
        with open(p, "rb") as f:
            train_hashes.add(hashlib.sha256(f.read()).hexdigest())

    clean_images = []
    for p in sorted((DATASET_ROOT / "valid/images").glob("*.*")):
        with open(p, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        if h not in train_hashes:
            clean_images.append(p)
    return clean_images

def extract_predictions(model, image_paths):
    all_raw_preds = []
    for idx, img_p in enumerate(image_paths):
        img = cv2.imread(str(img_p))
        if img is None:
            continue
        h, w = img.shape[:2]
        tiles = generate_tiles(w, h, TILE_SIZE, STRIDE)
        tile_imgs = [img[y1:y2, x1:x2] for x1, y1, x2, y2 in tiles]

        results = model.predict(tile_imgs, conf=0.15, verbose=False, device=0)
        img_preds = []
        for (x1, y1, x2, y2), res in zip(tiles, results):
            for box in res.boxes:
                cls_id = int(box.cls[0].item())
                conf = float(box.conf[0].item())
                bx1, by1, bx2, by2 = box.xyxy[0].cpu().numpy()
                img_preds.append((cls_id, conf, float(bx1 + x1), float(by1 + y1), float(bx2 + x1), float(by2 + y1)))
        all_raw_preds.append(img_preds)
    return all_raw_preds

def main():
    print("=" * 80)
    print(" 🔬 EXP-006: EVALUATION & HEAD-TO-HEAD ELIMINATION BENCHMARK")
    print("=" * 80)
    print(f"Candidate Checkpoint: {CHECKPOINT_PATH}")
    assert CHECKPOINT_PATH.exists(), f"Checkpoint not found at {CHECKPOINT_PATH}. Wait for training to complete."
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    print("Loading fine-tuned model checkpoint...")
    model = YOLO(str(CHECKPOINT_PATH))

    # Threshold dictionary: Structural at 0.25, Pathologies at 0.40
    threshold_dict = {}
    for c in CLASS_NAMES.keys():
        threshold_dict[c] = 0.25 if c in STRUCTURAL_CLASSES else 0.40

    # 1. Clean Validation Evaluation (111 OPGs)
    print("\n" + "-" * 60)
    print("STEP 1: Evaluating on 111 Clean Validation OPGs...")
    val_images = get_clean_val_images()
    val_labels_dir = DATASET_ROOT / "valid/labels"
    val_gts = [parse_labels(val_labels_dir / f"{p.stem}.txt", cv2.imread(str(p)).shape[1], cv2.imread(str(p)).shape[0]) for p in val_images]

    val_preds_raw = extract_predictions(model, val_images)
    val_preds_wbf = [class_specific_wbf(p, threshold_dict) for p in val_preds_raw]
    val_metrics = evaluate_detections(val_preds_wbf, val_gts)

    print(f"Validation mAP@50    : {val_metrics['mAP50']*100:.2f}%")
    print(f"Validation Precision : {val_metrics['precision']*100:.2f}%")
    print(f"Validation Recall    : {val_metrics['recall']*100:.2f}%")
    print(f"Validation F1-Score  : {val_metrics['f1']*100:.2f}%")

    # 2. Test Set Evaluation (100 OPGs)
    print("\n" + "-" * 60)
    print("STEP 2: Evaluating on 100 Independent Test OPGs...")
    test_images = sorted((DATASET_ROOT / "test/images").glob("*.*"))
    test_labels_dir = DATASET_ROOT / "test/labels"
    test_gts = [parse_labels(test_labels_dir / f"{p.stem}.txt", cv2.imread(str(p)).shape[1], cv2.imread(str(p)).shape[0]) for p in test_images]

    test_preds_raw = extract_predictions(model, test_images)
    test_preds_wbf = [class_specific_wbf(p, threshold_dict) for p in test_preds_raw]
    test_metrics = evaluate_detections(test_preds_wbf, test_gts)

    print(f"Test mAP@50          : {test_metrics['mAP50']*100:.2f}%")
    print(f"Test Precision       : {test_metrics['precision']*100:.2f}%")
    print(f"Test Recall          : {test_metrics['recall']*100:.2f}%")
    print(f"Test F1-Score        : {test_metrics['f1']*100:.2f}%")

    # Save results
    results_out = {
        "experiment": "EXP-006 Minority-Boosted Fine-Tuning",
        "checkpoint": str(CHECKPOINT_PATH),
        "val_metrics": val_metrics,
        "test_metrics": test_metrics
    }
    out_file = RESULTS_DIR / "exp006_results.json"
    with open(out_file, "w") as f:
        json.dump(results_out, f, indent=2)
    print(f"\nSaved results to {out_file}")

    # 3. Head-to-Head Comparison & Elimination Rule
    exp005_map50 = 54.62
    exp006_map50 = test_metrics['mAP50'] * 100

    print("\n" + "=" * 80)
    print(" 🏆 HEAD-TO-HEAD ELIMINATION DECISION")
    print("=" * 80)
    print(f"EXP-000 Baseline (Locked Production)       : 51.38% mAP@50")
    print(f"EXP-005 Dual-Scale Fusion (Candidate 1)     : {exp005_map50:.2f}% mAP@50")
    print(f"EXP-006 Minority Fine-Tuning (Candidate 2)  : {exp006_map50:.2f}% mAP@50")
    print("-" * 80)

    if exp006_map50 > exp005_map50:
        winner = "EXP-006 (Minority-Boosted Fine-Tuning)"
        loser = "EXP-005 (Dual-Scale Fusion)"
        margin = exp006_map50 - exp005_map50
        print(f" WINNER: {winner} (+{margin:.2f}% higher!)")
        print(f" ELIMINATED: {loser}")
    else:
        winner = "EXP-005 (Dual-Scale Multi-Tile Fusion)"
        loser = "EXP-006 (Minority-Boosted Fine-Tuning)"
        margin = exp005_map50 - exp006_map50
        print(f" WINNER: {winner} (+{margin:.2f}% higher!)")
        print(f" ELIMINATED: {loser}")
    print("=" * 80)

if __name__ == "__main__":
    main()
