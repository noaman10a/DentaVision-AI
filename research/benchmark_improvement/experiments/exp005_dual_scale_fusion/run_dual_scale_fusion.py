"""
DentaVision AI — Experiment EXP-005: Dual-Scale Multi-Tile Fusion
==================================================================
Hypothesis:
  Single-scale 640px native tiling suffers from severe spatial boundary-splitting (59.3%
  of Bone Resorption lesions cross tile boundaries), blinding the network to wide horizontal
  anatomical structures across the alveolar crest and jawline.
  
  By running a dual-scale sliding window pyramid:
    Scale 1: Native 640x640 sliding window (stride 448, 1:1 pixel scale for small 20px cavities)
    Scale 2: Contextual 960x960 sliding window (stride 672, downscaled to 640x640 for wide context)
  and fusing candidate detections via Class-Specific WBF:
    - Small cavities and root tips retain native resolution precision.
    - Bone loss and impacted teeth gain the full dental arch context needed to suppress false alarms.
  
Evaluation Protocol:
  - Validation: 111 clean, uncontaminated validation OPGs (1,434 ground truth annotations).
  - Test: 100 independent test OPGs (1,369 ground truth lesions).
  - Model: Locked best_model.pt (YOLO11m). Zero retraining.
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

EXP_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp005_dual_scale_fusion"
RESULTS_DIR = EXP_DIR / "results"
CACHE_DIR = EXP_DIR / "cache"

EXP004_CACHE = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp004_class_specific_wbf/cache"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}

STRUCTURAL_CLASSES = {0, 6, 10, 12, 13}
PATHOLOGY_CLASSES = {1, 2, 3, 4, 5, 7, 8, 9, 11}

# Dual-scale parameters
SCALE1_TILE = 640
SCALE1_STRIDE = 448

SCALE2_TILE = 960
SCALE2_STRIDE = 672

def generate_tiles(img_w, img_h, tile_size, stride):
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

def get_clean_val_images():
    train_dir = DATASET_ROOT / "train/images"
    val_dir = DATASET_ROOT / "valid/images"
    train_hashes = set()
    for p in train_dir.glob("*.*"):
        with open(p, "rb") as f:
            train_hashes.add(hashlib.sha256(f.read()).hexdigest())
    clean_val = []
    for p in sorted(list(val_dir.glob("*.jpg")) + list(val_dir.glob("*.png"))):
        with open(p, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        if h not in train_hashes:
            clean_val.append(p)
    return clean_val

def get_test_images():
    test_dir = DATASET_ROOT / "test/images"
    return sorted(list(test_dir.glob("*.jpg")) + list(test_dir.glob("*.png")))

def extract_scale2_detections(model, image_paths, cache_path):
    """Runs 960px sliding window (downscaled to 640px) and caches raw detections."""
    if cache_path.exists():
        print(f" Loading cached 960px contextual detections from: {cache_path.name}")
        with open(cache_path, "r") as f:
            return json.load(f)

    print(f" Running 960px contextual sliding window on {len(image_paths)} images...")
    t0 = time.time()
    scale2_dets = []

    for idx, img_p in enumerate(image_paths):
        img = cv2.imread(str(img_p))
        if img is None:
            scale2_dets.append([])
            continue
        h, w = img.shape[:2]
        tiles = generate_tiles(w, h, tile_size=SCALE2_TILE, stride=SCALE2_STRIDE)
        img_dets = []

        for tx1, ty1, tx2, ty2 in tiles:
            crop = img[ty1:ty2, tx1:tx2]
            th, tw = crop.shape[:2]
            if th < SCALE2_TILE or tw < SCALE2_TILE:
                padded = np.zeros((SCALE2_TILE, SCALE2_TILE, 3), dtype=np.uint8)
                padded[:th, :tw] = crop
                crop = padded

            # Downscale 960x960 window to 640x640 for YOLO input
            tile_640 = cv2.resize(crop, (640, 640), interpolation=cv2.INTER_LINEAR)

            res = model.predict(tile_640, conf=0.001, iou=0.45, imgsz=640, verbose=False, device=0)
            if res and len(res) > 0 and res[0].boxes is not None:
                scale_x = SCALE2_TILE / 640.0  # 1.5
                scale_y = SCALE2_TILE / 640.0  # 1.5
                for b in res[0].boxes:
                    cls_id = int(b.cls[0])
                    conf = float(b.conf[0])
                    bx1, by1, bx2, by2 = b.xyxy[0].cpu().numpy()
                    # Rescale from 640 back to 960 space, then add tile offset tx1, ty1
                    x1_orig = max(0, min(float(bx1) * scale_x + tx1, w))
                    y1_orig = max(0, min(float(by1) * scale_y + ty1, h))
                    x2_orig = max(0, min(float(bx2) * scale_x + tx1, w))
                    y2_orig = max(0, min(float(by2) * scale_y + ty1, h))
                    if x2_orig > x1_orig and y2_orig > y1_orig:
                        img_dets.append((cls_id, conf, x1_orig, y1_orig, x2_orig, y2_orig))

        scale2_dets.append(img_dets)
        if (idx + 1) % 25 == 0 or (idx + 1) == len(image_paths):
            print(f"   [{idx+1:3d}/{len(image_paths)}] Processed in {time.time()-t0:.1f}s")

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(scale2_dets, f)
    print(f" Cached 960px detections to: {cache_path}")
    return scale2_dets

def evaluate_config(fused_dets, gts, class_thresholds):
    all_preds = [class_specific_wbf(dets, class_thresholds) for dets in fused_dets]
    res = evaluate_detections(all_preds, gts, iou_thresh=0.5)
    valid_classes = [c for c, m in res.items() if m['n_gt'] > 0]
    mAP50 = float(np.mean([res[c]['AP'] for c in valid_classes])) if valid_classes else 0.0
    mP = float(np.mean([res[c]['P'] for c in valid_classes])) if valid_classes else 0.0
    mR = float(np.mean([res[c]['R'] for c in valid_classes])) if valid_classes else 0.0
    mF1 = float(2 * mP * mR / (mP + mR)) if (mP + mR) > 0 else 0.0
    return {
        'mAP50': mAP50,
        'precision': mP,
        'recall': mR,
        'f1': mF1,
        'class_breakdown': {CLASS_NAMES[c]: res[c] for c in sorted(CLASS_NAMES.keys())}
    }

def main():
    print("=" * 95)
    print(" 🚀 EXPERIMENT EXP-005: DUAL-SCALE MULTI-TILE PYRAMID FUSION (640px + 960px)")
    print("=" * 95)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    model = YOLO(str(MODEL_PATH))
    print(f"Loaded Production Champion: {MODEL_PATH.name}")

    # Load pre-cached 640px detections from EXP-004
    val_640_cache = EXP004_CACHE / "clean_val_raw_dets.json"
    test_640_cache = EXP004_CACHE / "test_raw_dets.json"

    with open(val_640_cache) as f:
        val_data_640 = json.load(f)
    val_640_dets, val_gts = val_data_640['raw_dets'], val_data_640['gts']

    with open(test_640_cache) as f:
        test_data_640 = json.load(f)
    test_640_dets, test_gts = test_data_640['raw_dets'], test_data_640['gts']

    clean_val_imgs = get_clean_val_images()
    test_imgs = get_test_images()

    # Extract 960px contextual detections
    val_960_cache = CACHE_DIR / "clean_val_960_raw_dets.json"
    val_960_dets = extract_scale2_detections(model, clean_val_imgs, val_960_cache)

    test_960_cache = CACHE_DIR / "test_960_raw_dets.json"
    test_960_dets = extract_scale2_detections(model, test_imgs, test_960_cache)

    # Fuse Scale 1 (640px) and Scale 2 (960px) detections per image
    val_dual_dets = [d640 + d960 for d640, d960 in zip(val_640_dets, val_960_dets)]
    test_dual_dets = [d640 + d960 for d640, d960 in zip(test_640_dets, test_960_dets)]

    print(f"\nAverage Candidate Boxes per Image:")
    print(f"  Scale 1 (640px native)     : {np.mean([len(d) for d in val_640_dets]):.1f} boxes")
    print(f"  Scale 2 (960px contextual) : {np.mean([len(d) for d in val_960_dets]):.1f} boxes")
    print(f"  Dual-Scale Combined        : {np.mean([len(d) for d in val_dual_dets]):.1f} boxes")

    # Step 1: Validation Tuning
    print("\n" + "-" * 80)
    print(" 🎯 STEP 1: EVALUATING DUAL-SCALE ON CLEAN VALIDATION SET (111 OPGs)")
    print("-" * 80)

    # Test baseline thresholds vs winning EXP-004 thresholds
    th_single_winner = {c: 0.25 if c in STRUCTURAL_CLASSES else 0.40 for c in CLASS_NAMES}
    th_dual_options = {
        "Single-Scale 640px (EXP-004 Baseline)": (val_640_dets, th_single_winner),
        "Scale-2 Only (960px Contextual Only)": (val_960_dets, th_single_winner),
        "Dual-Scale Fused (Struct 0.25, Path 0.40)": (val_dual_dets, th_single_winner),
        "Dual-Scale Fused (Struct 0.30, Path 0.40)": (val_dual_dets, {c: 0.30 if c in STRUCTURAL_CLASSES else 0.40 for c in CLASS_NAMES}),
        "Dual-Scale Fused (Struct 0.30, Path 0.45)": (val_dual_dets, {c: 0.30 if c in STRUCTURAL_CLASSES else 0.45 for c in CLASS_NAMES}),
        "Dual-Scale Fused (Struct 0.25, Path 0.45)": (val_dual_dets, {c: 0.25 if c in STRUCTURAL_CLASSES else 0.45 for c in CLASS_NAMES}),
    }

    val_eval_results = {}
    print(f" {'Configuration':<42s} | {'Val mAP@50':>10s} | {'Val Prec':>9s} | {'Val Rec':>8s} | {'Bone AP':>9s} | {'Caries AP':>10s}")
    print("-" * 98)

    best_dual_cfg = None
    best_dual_val_map = -1.0

    for name, (dets, th_map) in th_dual_options.items():
        res = evaluate_config(dets, val_gts, th_map)
        val_eval_results[name] = res
        bone_ap = res['class_breakdown']['Bone_resorbtion']['AP'] * 100
        caries_ap = res['class_breakdown']['Carious_lesion']['AP'] * 100
        print(f" {name:<42s} | {res['mAP50']*100:9.2f}% | {res['precision']*100:8.2f}% | {res['recall']*100:7.2f}% | {bone_ap:8.2f}% | {caries_ap:9.2f}%")

        if "Dual-Scale Fused" in name and res['mAP50'] > best_dual_val_map:
            best_dual_val_map = res['mAP50']
            best_dual_cfg = name

    print("-" * 98)
    print(f" 🏆 WINNING DUAL-SCALE CONFIG ON VALIDATION: {best_dual_cfg} (Val mAP@50 = {best_dual_val_map*100:.2f}%)")

    # Step 2: Final Evaluation on 100 Test OPGs
    print("\n" + "-" * 80)
    print(" 🌟 STEP 2: UNBIASED EVALUATION ON UNTOUCHED TEST SET (100 OPGs)")
    print("-" * 80)

    winning_th_map = th_dual_options[best_dual_cfg][1]

    test_cfgs = {
        "EXP-000 Baseline (Uniform 0.40)": (test_640_dets, {c: 0.40 for c in CLASS_NAMES}),
        "EXP-004 Champion (Class-Specific 640px)": (test_640_dets, th_single_winner),
        f"EXP-005 Dual-Scale ({best_dual_cfg})": (test_dual_dets, winning_th_map)
    }

    test_results = {}
    for name, (dets, th_map) in test_cfgs.items():
        res = evaluate_config(dets, test_gts, th_map)
        test_results[name] = res

    print("\n" + "=" * 105)
    print(" 📊 FINAL BENCHMARK COMPARISON ON UNTOUCHED 100 TEST RADIOGRAPHS")
    print("=" * 105)
    print(f" {'Configuration':<42s} | {'mAP@50':>9s} | {'Δ vs Base':>9s} | {'Precision':>9s} | {'Recall':>8s} | {'F1':>7s} | {'Bone AP':>9s}")
    print("-" * 105)

    base_map = test_results["EXP-000 Baseline (Uniform 0.40)"]['mAP50']
    for name, r in test_results.items():
        delta = (r['mAP50'] - base_map) * 100
        sign = "+" if delta >= 0 else ""
        b_ap = r['class_breakdown']['Bone_resorbtion']['AP'] * 100
        print(f" {name:<42s} | {r['mAP50']*100:8.2f}% | {sign}{delta:7.2f}% | {r['precision']*100:8.2f}% | {r['recall']*100:7.2f}% | {r['f1']*100:6.2f}% | {b_ap:8.2f}%")
    print("=" * 105)

    # Detailed Per-Class Comparison Table
    exp005_res = test_results[f"EXP-005 Dual-Scale ({best_dual_cfg})"]
    exp004_res = test_results["EXP-004 Champion (Class-Specific 640px)"]
    exp000_res = test_results["EXP-000 Baseline (Uniform 0.40)"]

    print("\n🔬 EXP-005 DUAL-SCALE PER-CLASS IMPACT TABLE:")
    print(f" {'Class Name':<23s} | {'EXP-000 AP':>11s} | {'EXP-004 AP':>11s} | {'EXP-005 AP':>11s} | {'Δ vs Base':>9s} | {'Δ vs EXP-004':>12s}")
    print("-" * 92)
    for cid in sorted(CLASS_NAMES.keys()):
        cname = CLASS_NAMES[cid]
        ap0 = exp000_res['class_breakdown'][cname]['AP'] * 100
        ap4 = exp004_res['class_breakdown'][cname]['AP'] * 100
        ap5 = exp005_res['class_breakdown'][cname]['AP'] * 100
        d_base = ap5 - ap0
        d_004 = ap5 - ap4
        s_base = "+" if d_base >= 0 else ""
        s_004 = "+" if d_004 >= 0 else ""
        print(f" {cname:<23s} | {ap0:10.2f}% | {ap4:10.2f}% | {ap5:10.2f}% | {s_base}{d_base:7.2f}% | {s_004}{d_004:10.2f}%")
    print("-" * 92)

    out_file = RESULTS_DIR / "exp005_dual_scale_results.json"
    with open(out_file, "w") as f:
        json.dump({
            'selected_config': best_dual_cfg,
            'val_results': val_eval_results,
            'test_results': test_results
        }, f, indent=2)
    print(f"\n Artifacts saved to: {out_file}")

if __name__ == "__main__":
    main()
