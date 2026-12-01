"""
DentaVision AI — Fast Test of Bilateral Symmetry TTA (Test-Time Augmentation)
=============================================================================
Dental panoramic radiographs are anatomically bilaterally symmetric.
Does flipping the image horizontally (mirroring left-to-right) and fusing detections
via WBF boost detection recall and precision without retraining?
"""

import cv2
import json
import numpy as np
from pathlib import Path
from collections import defaultdict
from ultralytics import YOLO

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
DATASET_ROOT = PROJECT_ROOT / "dataset/DentaVision_Datasets/01_Dental_Condition_Detection/panoramic_radiography_yolo_dataset_14_classes"
MODEL_PATH = PROJECT_ROOT / "ai_service/model/checkpoints/best_model.pt"

CLASS_NAMES = {
    0: "Implant", 1: "Prosthetic_restoration", 2: "Obturation",
    3: "Endodontic_treatment", 4: "Carious_lesion", 5: "Bone_resorbtion",
    6: "Impacted_tooth", 7: "Apical_periodontitis", 8: "Root_fragment",
    9: "Furcation_lesion", 10: "Apical_surgery", 11: "Root_resorption",
    12: "Orthodontic_device", 13: "Surgical_device"
}
STRUCTURAL_CLASSES = {0, 6, 10, 12, 13}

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
    return float(map50)

def main():
    print("=" * 70)
    print(" 🔬 TESTING BILATERAL SYMMETRY TTA ON CLEAN VALIDATION SET")
    print("=" * 70)
    model = YOLO(str(MODEL_PATH))

    import hashlib
    train_hashes = set(hashlib.sha256(open(p, "rb").read()).hexdigest() for p in (DATASET_ROOT / "train/images").glob("*.*"))
    val_images = [p for p in sorted((DATASET_ROOT / "valid/images").glob("*.*")) if hashlib.sha256(open(p, "rb").read()).hexdigest() not in train_hashes][:25] # Test on first 25 clean val OPGs
    val_gts = [parse_labels(DATASET_ROOT / f"valid/labels/{p.stem}.txt", cv2.imread(str(p)).shape[1], cv2.imread(str(p)).shape[0]) for p in val_images]

    class_thresh = {c: (0.25 if c in STRUCTURAL_CLASSES else 0.40) for c in CLASS_NAMES.keys()}

    preds_standard = []
    preds_tta = []

    for img_p in val_images:
        img = cv2.imread(str(img_p))
        h, w = img.shape[:2]

        # 1. Standard 640px tiles
        tiles = generate_tiles(w, h, 640, 448)
        tile_imgs = [img[y1:y2, x1:x2] for x1, y1, x2, y2 in tiles]
        res = model.predict(tile_imgs, conf=0.15, verbose=False, device=0)
        std_dets = []
        for (x1, y1, x2, y2), r in zip(tiles, res):
            for b in r.boxes:
                bx1, by1, bx2, by2 = b.xyxy[0].cpu().numpy()
                std_dets.append((int(b.cls[0].item()), float(b.conf[0].item()), float(bx1 + x1), float(by1 + y1), float(bx2 + x1), float(by2 + y1)))

        # 2. Horizontal Flip tiles (mirror left-to-right)
        img_flipped = cv2.flip(img, 1) # Flip horizontally
        flip_tile_imgs = [img_flipped[y1:y2, x1:x2] for x1, y1, x2, y2 in tiles]
        res_flip = model.predict(flip_tile_imgs, conf=0.15, verbose=False, device=0)
        flip_dets = []
        for (x1, y1, x2, y2), r in zip(tiles, res_flip):
            for b in r.boxes:
                bx1, by1, bx2, by2 = b.xyxy[0].cpu().numpy()
                # Global coords on flipped image:
                gx1, gy1, gx2, gy2 = bx1 + x1, by1 + y1, bx2 + x1, by2 + y1
                # Unflip x-coords back to original image space:
                orig_x1 = w - gx2
                orig_x2 = w - gx1
                flip_dets.append((int(b.cls[0].item()), float(b.conf[0].item()), float(orig_x1), float(gy1), float(orig_x2), float(gy2)))

        # Fuse
        std_merged = class_specific_wbf(std_dets, class_thresh)
        tta_merged = class_specific_wbf(std_dets + flip_dets, class_thresh)

        preds_standard.append(std_merged)
        preds_tta.append(tta_merged)

    map_std = evaluate_detections(preds_standard, val_gts)
    map_tta = evaluate_detections(preds_tta, val_gts)

    print(f"Standard 640px Val mAP@50     : {map_std*100:.2f}%")
    print(f"Bilateral Flip TTA Val mAP@50 : {map_tta*100:.2f}%")
    delta = (map_tta - map_std) * 100
    print(f"Bilateral Symmetry Delta      : {'+' if delta >= 0 else ''}{delta:.2f}%")
    print("=" * 70)

if __name__ == "__main__":
    main()
