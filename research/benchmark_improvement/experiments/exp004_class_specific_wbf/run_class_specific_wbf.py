"""
DentaVision AI — Experiment EXP-004: Class-Specific WBF Threshold Optimization
==============================================================================
Hypothesis:
  A uniform WBF IoU threshold across all 14 dental classes creates an unavoidable trade-off:
  - An aggressive threshold (0.30) eliminates cross-tile duplicate boxes for large, rigid structures
    (Implants, Impacted teeth, Surgical screws), boosting precision.
  - However, 0.30 harms delicate, closely spaced pathologies (Carious lesions, Obturations) by
    erroneously merging two adjacent proximal lesions on contacting teeth into a single box.
  
  By decoupling the merging threshold:
  - Structural / Hardware / Rigid Classes -> IoU = 0.30 (aggressive duplicate suppression)
  - Subtle / Proximal / Adjacent Pathology Classes -> IoU = 0.40 (conservative boundary protection)
  
  We will achieve the precision boost of EXP-002 without the -0.74% AP penalty on Carious lesions.

Validation & Evaluation Protocol:
  1. Validation Tuning: Calibrated strictly on the 111 CLEAN, UNCONTAMINATED validation OPGs
     (1,434 ground truth annotations, 0% train leakage).
  2. Final Evaluation: Evaluated ONCE on the untouched 100-image test set (1,369 ground truth lesions).
  3. Model Protection: Locked best_model.pt is used for inference only. Zero retraining.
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

EXP_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp004_class_specific_wbf"
RESULTS_DIR = EXP_DIR / "results"
CACHE_DIR = EXP_DIR / "cache"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}

# Group classifications based on clinical morphology:
# Structural/Hardware/Macro: Large, rigid, high-contrast, high duplicate-box risk across tiles
STRUCTURAL_CLASSES = {0, 6, 10, 12, 13}  # Implant, Impacted_tooth, Apical_surgery, Ortho_device, Surgical_device

# Proximal/Delicate/Pathology: Small, faint, or closely spaced along tooth contacts
PATHOLOGY_CLASSES = {1, 2, 3, 4, 5, 7, 8, 9, 11}  # Restorations, Obturation, Endo, Caries, Bone, Apical, Root frag, Furcation, Root resorp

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

def class_specific_wbf(detections, class_thresholds):
    """
    Weighted Box Fusion with per-class IoU thresholding.
    class_thresholds: dict {cls_id: iou_thresh}
    """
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
    """Returns list of validation image paths that have NO duplicate in train."""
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

def extract_raw_detections(model, image_paths, label_dir, cache_path):
    """Runs sliding window tiled inference and caches raw tile detections to JSON."""
    if cache_path.exists():
        print(f" Loading cached raw detections from: {cache_path.name}")
        with open(cache_path, "r") as f:
            data = json.load(f)
        return data['raw_dets'], data['gts']

    print(f" Running GPU tiled inference on {len(image_paths)} images...")
    t0 = time.time()
    raw_dets = []
    gts = []

    for idx, img_p in enumerate(image_paths):
        img = cv2.imread(str(img_p))
        if img is None:
            raw_dets.append([])
            gts.append([])
            continue
        h, w = img.shape[:2]
        lbl_p = label_dir / f"{img_p.stem}.txt"
        gts.append(parse_labels(lbl_p, w, h))

        tiles = generate_tiles(w, h, stride=STRIDE)
        img_dets = []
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
                        img_dets.append((cls_id, conf, x1_orig, y1_orig, x2_orig, y2_orig))

        raw_dets.append(img_dets)
        if (idx + 1) % 25 == 0 or (idx + 1) == len(image_paths):
            print(f"   [{idx+1:3d}/{len(image_paths)}] Processed in {time.time()-t0:.1f}s")

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump({'raw_dets': raw_dets, 'gts': gts}, f)
    print(f" Cached raw detections to: {cache_path}")
    return raw_dets, gts

def evaluate_config(raw_dets, gts, class_thresholds):
    all_preds = [class_specific_wbf(dets, class_thresholds) for dets in raw_dets]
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
    print("=" * 90)
    print(" 🔬 EXPERIMENT EXP-004: CLASS-SPECIFIC WBF OPTIMIZATION")
    print("=" * 90)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    model = YOLO(str(MODEL_PATH))
    print(f"Loaded Production Champion: {MODEL_PATH.name}")

    # Step 1: Clean Validation Set Partition (111 OPGs)
    clean_val_imgs = get_clean_val_images()
    val_lbl_dir = DATASET_ROOT / "valid/labels"
    print(f"Clean Validation Images (Zero Leakage): {len(clean_val_imgs)}")

    val_cache = CACHE_DIR / "clean_val_raw_dets.json"
    val_raw_dets, val_gts = extract_raw_detections(model, clean_val_imgs, val_lbl_dir, val_cache)

    # Step 2: Grid Search on Clean Validation Images
    print("\n" + "-" * 70)
    print(" 🎯 STEP 1: HYPERPARAMETER TUNING ON CLEAN VALIDATION SET (111 OPGs)")
    print("-" * 70)

    # Candidate Configurations:
    # We test structural threshold in [0.25, 0.30, 0.35, 0.40]
    # and pathology threshold in [0.35, 0.40, 0.45]
    structural_options = [0.25, 0.30, 0.35, 0.40]
    pathology_options = [0.35, 0.40, 0.45]

    configs = {}
    # Reference benchmarks:
    configs["Uniform_WBF_0.40 (Baseline Reference)"] = {c: 0.40 for c in CLASS_NAMES}
    configs["Uniform_WBF_0.30 (EXP-002 Reference)"] = {c: 0.30 for c in CLASS_NAMES}

    for s_th in structural_options:
        for p_th in pathology_options:
            if s_th == p_th:
                continue
            name = f"Struct_{s_th:.2f}_Path_{p_th:.2f}"
            th_map = {}
            for c in CLASS_NAMES:
                th_map[c] = s_th if c in STRUCTURAL_CLASSES else p_th
            configs[name] = th_map

    val_results = {}
    print(f" {'Configuration':<38s} | {'Val mAP@50':>10s} | {'Val Prec':>9s} | {'Val Rec':>8s} | {'Caries AP':>10s} | {'Implant AP':>11s}")
    print("-" * 95)

    best_val_cfg = None
    best_val_map = -1.0

    for name, th_map in configs.items():
        res = evaluate_config(val_raw_dets, val_gts, th_map)
        val_results[name] = res
        caries_ap = res['class_breakdown']['Carious_lesion']['AP'] * 100
        implant_ap = res['class_breakdown']['Implant']['AP'] * 100
        print(f" {name:<38s} | {res['mAP50']*100:9.2f}% | {res['precision']*100:8.2f}% | {res['recall']*100:7.2f}% | {caries_ap:9.2f}% | {implant_ap:10.2f}%")

        if res['mAP50'] > best_val_map:
            best_val_map = res['mAP50']
            best_val_cfg = name

    print("-" * 95)
    print(f" 🏆 WINNER SELECTED ON CLEAN VALIDATION SET: {best_val_cfg} (Val mAP@50 = {best_val_map*100:.2f}%)")

    # Step 3: Single Final Evaluation on 100-Image Untouched Test Set
    print("\n" + "-" * 70)
    print(" 🌟 STEP 2: UNBIASED EVALUATION ON UNTOUCHED TEST SET (100 OPGs)")
    print("-" * 70)

    test_imgs = get_test_images()
    test_lbl_dir = DATASET_ROOT / "test/labels"
    test_cache = CACHE_DIR / "test_raw_dets.json"
    test_raw_dets, test_gts = extract_raw_detections(model, test_imgs, test_lbl_dir, test_cache)

    # Evaluate EXP-000 Baseline, EXP-002, and EXP-004 Winner on Test Set
    test_results = {}
    test_eval_cfgs = {
        "EXP-000 Baseline (Uniform 0.40)": configs["Uniform_WBF_0.40 (Baseline Reference)"],
        "EXP-002 Candidate (Uniform 0.30)": configs["Uniform_WBF_0.30 (EXP-002 Reference)"],
        f"EXP-004 Selected ({best_val_cfg})": configs[best_val_cfg]
    }

    for name, th_map in test_eval_cfgs.items():
        res = evaluate_config(test_raw_dets, test_gts, th_map)
        test_results[name] = res

    print("\n" + "=" * 100)
    print(" 📊 FINAL BENCHMARK COMPARISON ON UNTOUCHED 100 TEST RADIOGRAPHS")
    print("=" * 100)
    print(f" {'Configuration':<36s} | {'mAP@50':>9s} | {'Δ vs Base':>9s} | {'Precision':>9s} | {'Recall':>8s} | {'F1':>7s} | {'Caries AP':>10s}")
    print("-" * 100)

    base_map = test_results["EXP-000 Baseline (Uniform 0.40)"]['mAP50']
    for name, r in test_results.items():
        delta = (r['mAP50'] - base_map) * 100
        sign = "+" if delta >= 0 else ""
        c_ap = r['class_breakdown']['Carious_lesion']['AP'] * 100
        print(f" {name:<36s} | {r['mAP50']*100:8.2f}% | {sign}{delta:7.2f}% | {r['precision']*100:8.2f}% | {r['recall']*100:7.2f}% | {r['f1']*100:6.2f}% | {c_ap:9.2f}%")
    print("=" * 100)

    # Detailed Per-Class Breakdown of the EXP-004 Winner
    exp004_res = test_results[f"EXP-004 Selected ({best_val_cfg})"]
    exp000_res = test_results["EXP-000 Baseline (Uniform 0.40)"]
    exp002_res = test_results["EXP-002 Candidate (Uniform 0.30)"]

    print("\n🔬 EXP-004 PER-CLASS IMPACT TABLE:")
    print(f" {'Class Name':<23s} | {'EXP-000 AP':>11s} | {'EXP-002 AP':>11s} | {'EXP-004 AP':>11s} | {'Δ vs Base':>9s} | {'Threshold':>10s}")
    print("-" * 88)
    winning_th_map = configs[best_val_cfg]
    for cid in sorted(CLASS_NAMES.keys()):
        cname = CLASS_NAMES[cid]
        ap0 = exp000_res['class_breakdown'][cname]['AP'] * 100
        ap2 = exp002_res['class_breakdown'][cname]['AP'] * 100
        ap4 = exp004_res['class_breakdown'][cname]['AP'] * 100
        d = ap4 - ap0
        sign = "+" if d >= 0 else ""
        th = winning_th_map[cid]
        print(f" {cname:<23s} | {ap0:10.2f}% | {ap2:10.2f}% | {ap4:10.2f}% | {sign}{d:7.2f}% | {th:9.2f}")
    print("-" * 88)

    # Save complete artifacts
    out_file = RESULTS_DIR / "exp004_class_specific_wbf_results.json"
    with open(out_file, "w") as f:
        json.dump({
            'selected_config': best_val_cfg,
            'thresholds': {CLASS_NAMES[c]: winning_th_map[c] for c in sorted(CLASS_NAMES.keys())},
            'val_results': val_results,
            'test_results': test_results
        }, f, indent=2)
    print(f"\n Artifacts saved to: {out_file}")

if __name__ == "__main__":
    main()
