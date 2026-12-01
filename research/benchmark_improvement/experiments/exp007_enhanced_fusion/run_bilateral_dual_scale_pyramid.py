"""
DentaVision AI — Experiment EXP-007: Dual-Scale Multi-Tile Vision Pyramid with Bilateral Symmetry TTA
====================================================================================================
Hypothesis:
  Combining:
  1. Multi-scale spatial pyramid tiling (640px native + 960px contextual)
  2. Bilateral anatomical symmetry Test-Time Augmentation (Horizontal Flip Left-to-Right)
  3. Class-Specific Weighted Box Fusion (Structural 0.25, Pathology 0.40)
  Will eliminate angular projection blind spots and tile-edge cutoffs, capturing subtle lesions
  and reinforcing high-confidence detections across the entire dental arch without retraining.

Protocol:
  1. Calibrate on 111 clean validation OPGs (1,434 ground truth annotations).
  2. Single-pass evaluation on 100 untouched test OPGs (1,369 ground truth annotations).
  3. Locked production checkpoint best_model.pt remains 100% untouched.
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
MODEL_PATH = PROJECT_ROOT / "ai_service/model/checkpoints/best_model.pt"

EXP_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp007_enhanced_fusion"
CACHE_DIR = EXP_DIR / "cache"
RESULTS_DIR = EXP_DIR / "results"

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
PATHOLOGY_CLASSES = {1, 2, 3, 4, 5, 7, 8, 9, 11}

def generate_tiles(img_w, img_h, tile_size=640, stride=448):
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
        f1_curve = 2 * precisions * recalls / np.maximum(precisions + recalls, 1e-10)
        best_idx = int(np.argmax(f1_curve)) if len(f1_curve) > 0 else 0

        p_val = float(precisions[best_idx]) if len(precisions) > 0 else 0.0
        r_val = float(recalls[best_idx]) if len(recalls) > 0 else 0.0
        f1_val = float(f1_curve[best_idx]) if len(f1_curve) > 0 else 0.0
        ap_val = compute_ap(recalls, precisions)

        results[cls_id] = {
            'P': p_val, 'R': r_val, 'AP': float(ap_val), 'F1': f1_val,
            'TP': int(cum_tp[best_idx]) if len(cum_tp) > 0 else 0,
            'FP': int(cum_fp[best_idx]) if len(cum_fp) > 0 else 0,
            'FN': n_gt - (int(cum_tp[best_idx]) if len(cum_tp) > 0 else 0),
            'n_gt': n_gt, 'n_pred': len(preds)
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

def extract_flipped_detections(model, image_paths, cache_file):
    """
    Extracts detections from horizontally mirrored OPGs and un-flips coordinates:
      - Flip image horizontally (cv2.flip(img, 1))
      - Extract 640px native tiles (stride 448)
      - Extract 960px contextual tiles (stride 672, downscaled to 640px)
      - Map detected coordinates back to original non-flipped image coordinate system:
          orig_x1 = img_w - flipped_x2
          orig_x2 = img_w - flipped_x1
    """
    if cache_file.exists():
        print(f"Loading cached flipped detections: {cache_file.name}")
        with open(cache_file) as f:
            data = json.load(f)
        return data['dets_640_flip'], data['dets_960_flip']

    print(f"Extracting flipped pyramid detections for {len(image_paths)} images...")
    start_t = time.time()
    dets_640_flip = []
    dets_960_flip = []

    for idx, img_p in enumerate(image_paths):
        img = cv2.imread(str(img_p))
        if img is None:
            continue
        h, w = img.shape[:2]
        img_flip = cv2.flip(img, 1)

        # Scale 1: 640px tiles on flipped image
        tiles_640 = generate_tiles(w, h, 640, 448)
        crops_640 = [img_flip[y1:y2, x1:x2] for x1, y1, x2, y2 in tiles_640]
        res_640 = model.predict(crops_640, conf=0.15, verbose=False, device=0)
        img_640_dets = []
        for (x1, y1, x2, y2), r in zip(tiles_640, res_640):
            for b in r.boxes:
                bx1, by1, bx2, by2 = b.xyxy[0].cpu().numpy()
                gx1, gy1, gx2, gy2 = bx1 + x1, by1 + y1, bx2 + x1, by2 + y1
                # Unflip x-coordinates
                ox1, ox2 = w - gx2, w - gx1
                img_640_dets.append((int(b.cls[0].item()), float(b.conf[0].item()), float(ox1), float(gy1), float(ox2), float(gy2)))
        dets_640_flip.append(img_640_dets)

        # Scale 2: 960px tiles on flipped image (downscaled to 640px)
        tiles_960 = generate_tiles(w, h, 960, 672)
        crops_960 = [cv2.resize(img_flip[y1:y2, x1:x2], (640, 640)) for x1, y1, x2, y2 in tiles_960]
        res_960 = model.predict(crops_960, conf=0.15, verbose=False, device=0)
        img_960_dets = []
        scale_factor = 960 / 640
        for (x1, y1, x2, y2), r in zip(tiles_960, res_960):
            for b in r.boxes:
                bx1, by1, bx2, by2 = b.xyxy[0].cpu().numpy()
                gx1 = bx1 * scale_factor + x1
                gy1 = by1 * scale_factor + y1
                gx2 = bx2 * scale_factor + x1
                gy2 = by2 * scale_factor + y1
                # Unflip x-coordinates
                ox1, ox2 = w - gx2, w - gx1
                img_960_dets.append((int(b.cls[0].item()), float(b.conf[0].item()), float(ox1), float(gy1), float(ox2), float(gy2)))
        dets_960_flip.append(img_960_dets)

        if (idx + 1) % 25 == 0 or (idx + 1) == len(image_paths):
            print(f"  Processed [{idx+1}/{len(image_paths)}] in {time.time()-start_t:.1f}s")

    cache_file.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_file, "w") as f:
        json.dump({'dets_640_flip': dets_640_flip, 'dets_960_flip': dets_960_flip}, f)
    print(f"Cached flipped detections to {cache_file.name} ({time.time()-start_t:.1f}s)")
    return dets_640_flip, dets_960_flip

def main():
    print("=" * 85)
    print(" 🚀 EXP-007: DUAL-SCALE MULTI-TILE PYRAMID + BILATERAL SYMMETRY TTA")
    print("=" * 85)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Model Checkpoint: {MODEL_PATH} (Locked Production YOLO11m)")
    model = YOLO(str(MODEL_PATH))

    # 1. Load Pre-Existing Original Detections (from EXP-004 and EXP-005)
    print("\nLoading pre-existing original detections...")
    with open(EXP004_CACHE / "clean_val_raw_dets.json") as f:
        val_data_640 = json.load(f)
    val_640_orig, val_gts = val_data_640['raw_dets'], val_data_640['gts']

    with open(EXP004_CACHE / "test_raw_dets.json") as f:
        test_data_640 = json.load(f)
    test_640_orig, test_gts = test_data_640['raw_dets'], test_data_640['gts']

    with open(EXP005_CACHE / "clean_val_960_raw_dets.json") as f:
        val_960_orig = json.load(f)
    with open(EXP005_CACHE / "test_960_raw_dets.json") as f:
        test_960_orig = json.load(f)

    # 2. Extract Flipped Pyramid Detections
    print("\nExtracting Bilateral Mirrored Detections on GPU...")
    clean_val_imgs = get_clean_val_images()
    test_imgs = sorted((DATASET_ROOT / "test/images").glob("*.*"))

    val_640_flip, val_960_flip = extract_flipped_detections(model, clean_val_imgs, CACHE_DIR / "clean_val_flip_pyramid.json")
    test_640_flip, test_960_flip = extract_flipped_detections(model, test_imgs, CACHE_DIR / "test_flip_pyramid.json")

    # 3. Fuse 4-Way Multi-Scale Bilateral Detections
    # [Scale 1 Orig (640)] + [Scale 1 Mirrored (640)] + [Scale 2 Orig (960)] + [Scale 2 Mirrored (960)]
    print("\nFusing 4-Way Vision Pyramid (640-Orig + 640-Flip + 960-Orig + 960-Flip)...")
    val_pyramid_dets = [d1 + d2 + d3 + d4 for d1, d2, d3, d4 in zip(val_640_orig, val_640_flip, val_960_orig, val_960_flip)]
    test_pyramid_dets = [d1 + d2 + d3 + d4 for d1, d2, d3, d4 in zip(test_640_orig, test_640_flip, test_960_orig, test_960_flip)]

    print(f"Average Candidate Boxes per Image:")
    print(f"  Scale 1 (640px native)         : {np.mean([len(d) for d in val_640_orig]):.1f}")
    print(f"  Scale 2 (960px contextual)     : {np.mean([len(d) for d in val_960_orig]):.1f}")
    print(f"  4-Way Bilateral Vision Pyramid : {np.mean([len(d) for d in val_pyramid_dets]):.1f}")

    # 4. Step 1: Validation Calibration
    print("\n" + "-" * 75)
    print(" 🎯 STEP 1: VALIDATION EVALUATION ON 111 CLEAN OPGs")
    print("-" * 75)
    th_winner = {c: 0.25 if c in STRUCTURAL_CLASSES else 0.40 for c in CLASS_NAMES}

    val_fused_preds = [class_specific_wbf(d, th_winner) for d in val_pyramid_dets]
    val_results = evaluate_detections(val_fused_preds, val_gts)

    print(f"Validation mAP@50    : {val_results['mAP50']*100:.2f}% (vs 42.48% in EXP-005, 41.10% baseline)")
    print(f"Validation Precision : {val_results['precision']*100:.2f}%")
    print(f"Validation Recall    : {val_results['recall']*100:.2f}%")
    print(f"Validation F1-Score  : {val_results['f1']*100:.2f}%")

    # 5. Step 2: Test Benchmark Evaluation (100 Untouched OPGs)
    print("\n" + "-" * 75)
    print(" 🎯 STEP 2: TEST BENCHMARK EVALUATION ON 100 UNTOUCHED TEST OPGs")
    print("-" * 75)
    test_fused_preds = [class_specific_wbf(d, th_winner) for d in test_pyramid_dets]
    test_results = evaluate_detections(test_fused_preds, test_gts)

    print(f"Test mAP@50          : {test_results['mAP50']*100:.2f}%")
    print(f"Test Precision       : {test_results['precision']*100:.2f}%")
    print(f"Test Recall          : {test_results['recall']*100:.2f}%")
    print(f"Test F1-Score        : {test_results['f1']*100:.2f}%")

    # Per-Class Table
    print("\n" + "=" * 85)
    print(f"{'Class Name':<25} | {'EXP-000 Base':<12} | {'EXP-005':<10} | {'EXP-007':<10} | {'Delta vs Base':<12}")
    print("-" * 85)

    with open(EXP_DIR.parent / "exp005_dual_scale_fusion/results/exp005_dual_scale_results.json") as f:
        exp005_json = json.load(f)
    exp005_test_classes = exp005_json['test_results']['EXP-005 Dual-Scale (Dual-Scale Fused (Struct 0.25, Path 0.40))']['class_breakdown']

    # EXP-000 baseline lookup
    baseline_aps = {
        "Implant": 0.8719, "Prosthetic_restoration": 0.3842, "Obturation": 0.7782,
        "Endodontic_treatment": 0.8878, "Carious_lesion": 0.5395, "Bone_resorbtion": 0.2081,
        "Impacted_tooth": 0.7629, "Apical_periodontitis": 0.5100, "Root_fragment": 0.6551,
        "Furcation_lesion": 0.1310, "Apical_surgery": 0.0347, "Root_resorption": 0.0,
        "Orthodontic_device": 0.0521, "Surgical_device": 0.7533
    }

    for c_id in sorted(CLASS_NAMES.keys()):
        c_name = CLASS_NAMES[c_id]
        if c_name not in test_results['class_breakdown']:
            continue
        cur_ap = test_results['class_breakdown'][c_name]['AP'] * 100
        b_ap = baseline_aps.get(c_name, 0) * 100
        e5_ap = exp005_test_classes.get(c_name, {}).get('AP', 0) * 100
        d_base = cur_ap - b_ap
        print(f"{c_name:<25} | {b_ap:>10.2f}% | {e5_ap:>8.2f}% | {cur_ap:>8.2f}% | {'+' if d_base>=0 else ''}{d_base:>10.2f}%")

    print("=" * 85)

    # Save full results
    results_payload = {
        "experiment": "EXP-007 Dual-Scale Vision Pyramid with Bilateral Symmetry TTA",
        "checkpoint": str(MODEL_PATH),
        "val_metrics": val_results,
        "test_metrics": test_results
    }
    out_file = RESULTS_DIR / "exp007_results.json"
    with open(out_file, "w") as f:
        json.dump(results_payload, f, indent=2)
    print(f"\nSaved full results to {out_file}")

if __name__ == "__main__":
    main()
