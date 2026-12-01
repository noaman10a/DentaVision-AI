"""
DentaVision AI — Experiment EXP-003: Tufts Dental Dataset Converter & Tiling Pipeline
=====================================================================================
Purpose:
  Extracts and aligns the 1,000 Tufts panoramic radiographs from raw zip archives
  into an isolated derived research dataset:
    - 660 healthy radiographs -> converted to true negative background samples.
    - 340 diseased radiographs -> expert lesion polygons converted to YOLO boxes:
        * 'Periapical' (217 annotations) -> Class 7: Apical_periodontitis
        * 'Pericoronal' (48 annotations) -> Class 6: Impacted_tooth
        * 'Inter-Radicular' (4 annotations) -> Class 5: Bone_resorbtion
    - Radiographs are then sliced into native 640x640 sliding tiles (stride 448)
      to match our native-resolution YOLO11 pipeline.

Safety:
  - 100% isolated inside research/benchmark_improvement/derived_datasets/
  - Zero modification to original raw zip files in dataset/Datasets Tuff/
  - Zero modification to locked model weights or production configs.
"""

import os
import sys
import json
import zipfile
import time
import numpy as np
import cv2
from pathlib import Path
from PIL import Image

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
TUFTS_DIR = PROJECT_ROOT / "dataset/Datasets Tuff"
DERIVED_DIR = PROJECT_ROOT / "research/benchmark_improvement/derived_datasets/tufts_aligned_dataset"

RAW_IMAGES_DIR = DERIVED_DIR / "raw_images"
RAW_LABELS_DIR = DERIVED_DIR / "raw_labels"
TILED_IMAGES_DIR = DERIVED_DIR / "tiled/images"
TILED_LABELS_DIR = DERIVED_DIR / "tiled/labels"

# Class Mapping: Tufts -> DentaVision AI 14-Class Taxonomy
# 6: Impacted_tooth, 7: Apical_periodontitis, 5: Bone_resorbtion
TUFTS_CLASS_MAP = {
    "periapical": 7,       # Apical_periodontitis / Periapical lesion
    "pericoronal": 6,      # Impacted_tooth / pericoronal follicle
    "inter-radicular": 5,  # Bone_resorbtion / periodontal bone defect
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


def polygon_to_bbox(polygon, img_w, img_h):
    pts = np.array(polygon, dtype=np.float32)
    x_min = np.min(pts[:, 0])
    x_max = np.max(pts[:, 0])
    y_min = np.min(pts[:, 1])
    y_max = np.max(pts[:, 1])

    # Clamp to image bounds
    x_min = max(0.0, min(float(x_min), float(img_w)))
    x_max = max(0.0, min(float(x_max), float(img_w)))
    y_min = max(0.0, min(float(y_min), float(img_h)))
    y_max = max(0.0, min(float(y_max), float(img_h)))

    if x_max <= x_min or y_max <= y_min:
        return None

    # Return absolute pixel box (x1, y1, x2, y2)
    return (x_min, y_min, x_max, y_max)


def main():
    print("=" * 80)
    print(" 🦷 EXPERIMENT EXP-003: TUFTS DATASET CONVERTER & TILING PIPELINE")
    print("=" * 80)
    t0 = time.time()

    RAW_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    RAW_LABELS_DIR.mkdir(parents=True, exist_ok=True)
    TILED_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    TILED_LABELS_DIR.mkdir(parents=True, exist_ok=True)

    expert_zip_path = TUFTS_DIR / "Expert.zip"
    radiographs_zip_path = TUFTS_DIR / "Radiographs.zip"

    if not expert_zip_path.exists() or not radiographs_zip_path.exists():
        print(f"❌ Error: Required Tufts zip files not found in {TUFTS_DIR}")
        return

    # 1. Load expert.json
    print("Step 1: Reading Expert/expert.json...")
    with zipfile.ZipFile(expert_zip_path, "r") as ezf:
        with ezf.open("Expert/expert.json") as f:
            expert_data = json.load(f)
    print(f" Loaded {len(expert_data)} case records.")

    # Index by external ID (e.g. '1.JPG')
    expert_by_id = {item.get("External ID"): item for item in expert_data if "External ID" in item}

    # 2. Extract and convert full radiographs
    print("\nStep 2: Extracting radiographs and converting annotations...")
    total_extracted = 0
    total_annotations_mapped = 0
    class_counts = {7: 0, 6: 0, 5: 0}
    normal_cases = 0
    pathological_cases = 0

    with zipfile.ZipFile(radiographs_zip_path, "r") as rzf:
        image_names = [n for n in rzf.namelist() if n.lower().endswith(".jpg") and not n.startswith("__MACOSX")]
        print(f" Found {len(image_names)} radiographs in zip archive.")

        for idx, img_entry in enumerate(image_names):
            base_filename = Path(img_entry).name
            case_id = base_filename

            # Read image directly from zip
            img_bytes = rzf.read(img_entry)
            img_arr = np.frombuffer(img_bytes, np.uint8)
            img = cv2.imdecode(img_arr, cv2.IMREAD_COLOR)
            if img is None:
                continue

            img_h, img_w = img.shape[:2]
            dest_img_path = RAW_IMAGES_DIR / base_filename
            dest_lbl_path = RAW_LABELS_DIR / f"{Path(base_filename).stem}.txt"

            # Save extracted image
            cv2.imwrite(str(dest_img_path), img)
            total_extracted += 1

            # Parse annotations for this case
            label_lines = []
            case_data = expert_by_id.get(case_id, {})
            objs = case_data.get("Label", {}).get("objects", [])

            is_normal = True
            for obj in objs:
                val = obj.get("value", "").lower()
                title = obj.get("title", "").lower()
                mapped_cls = None

                for k, cid in TUFTS_CLASS_MAP.items():
                    if k in val or k in title:
                        mapped_cls = cid
                        break

                if mapped_cls is not None:
                    is_normal = False
                    polygons = obj.get("polygons", [])
                    for poly in polygons:
                        if len(poly) >= 3:
                            bbox = polygon_to_bbox(poly, img_w, img_h)
                            if bbox is not None:
                                x1, y1, x2, y2 = bbox
                                cx = (x1 + x2) / (2.0 * img_w)
                                cy = (y1 + y2) / (2.0 * img_h)
                                bw = (x2 - x1) / float(img_w)
                                bh = (y2 - y1) / float(img_h)

                                # Validate bounding limits
                                if 0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0 and bw > 0.0 and bh > 0.0:
                                    label_lines.append(f"{mapped_cls} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
                                    class_counts[mapped_cls] += 1
                                    total_annotations_mapped += 1

            # Write label file (empty if normal case, which is standard YOLO negative sample)
            with open(dest_lbl_path, "w") as lf:
                if label_lines:
                    lf.write("\n".join(label_lines) + "\n")

            if is_normal:
                normal_cases += 1
            else:
                pathological_cases += 1

            if (idx + 1) % 200 == 0 or (idx + 1) == len(image_names):
                print(f"  Processed [{idx+1:4d}/{len(image_names)}] radiographs (Mapped: {total_annotations_mapped} boxes)")

    print(f"\nStep 2 Complete:")
    print(f"  Extracted Radiographs: {total_extracted}")
    print(f"  Normal / Healthy Cases: {normal_cases} (pure negative samples)")
    print(f"  Pathological Cases: {pathological_cases}")
    print(f"  Mapped Annotations:")
    print(f"    - Class 7 (Apical_periodontitis): {class_counts[7]}")
    print(f"    - Class 6 (Impacted_tooth)     : {class_counts[6]}")
    print(f"    - Class 5 (Bone_resorbtion)    : {class_counts[5]}")

    # 3. Tiling Pipeline: Generate 640x640 native tiles
    print("\nStep 3: Generating native 640x640 sliding tiles (stride 448)...")
    total_tiles_generated = 0
    positive_tiles = 0
    negative_tiles = 0

    extracted_imgs = sorted(list(RAW_IMAGES_DIR.glob("*.JPG")) + list(RAW_IMAGES_DIR.glob("*.jpg")))
    for img_idx, img_path in enumerate(extracted_imgs):
        img = cv2.imread(str(img_path))
        if img is None:
            continue
        h, w = img.shape[:2]

        # Read full labels
        full_lbl_path = RAW_LABELS_DIR / f"{img_path.stem}.txt"
        gt_boxes = []
        if full_lbl_path.exists():
            for line in open(full_lbl_path):
                parts = line.strip().split()
                if len(parts) >= 5:
                    cls_id = int(parts[0])
                    cx, cy, bw, bh = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                    x1 = (cx - bw / 2.0) * w
                    y1 = (cy - bh / 2.0) * h
                    x2 = (cx + bw / 2.0) * w
                    y2 = (cy + bh / 2.0) * h
                    gt_boxes.append((cls_id, x1, y1, x2, y2))

        tiles = generate_tiles(w, h, stride=STRIDE)

        for t_idx, (tx1, ty1, tx2, ty2) in enumerate(tiles):
            tile_img = img[ty1:ty2, tx1:tx2]
            th, tw = tile_img.shape[:2]

            # Zero-pad if smaller than 640
            if th < TILE_SIZE or tw < TILE_SIZE:
                padded = np.zeros((TILE_SIZE, TILE_SIZE, 3), dtype=np.uint8)
                padded[:th, :tw] = tile_img
                tile_img = padded

            tile_name = f"{img_path.stem}_t{t_idx:02d}"
            tile_img_out = TILED_IMAGES_DIR / f"{tile_name}.jpg"
            tile_lbl_out = TILED_LABELS_DIR / f"{tile_name}.txt"

            cv2.imwrite(str(tile_img_out), tile_img)
            total_tiles_generated += 1

            # Compute tile-relative bounding boxes
            tile_labels = []
            for cls_id, gx1, gy1, gx2, gy2 in gt_boxes:
                # Intersection with tile
                ix1 = max(gx1, tx1)
                iy1 = max(gy1, ty1)
                ix2 = min(gx2, tx2)
                iy2 = min(gy2, ty2)

                if ix2 > ix1 and iy2 > iy1:
                    inter_area = (ix2 - ix1) * (iy2 - iy1)
                    orig_area = (gx2 - gx1) * (gy2 - gy1)
                    # Keep if at least 25% of lesion is inside tile
                    if inter_area / orig_area >= 0.25:
                        lx1 = ix1 - tx1
                        ly1 = iy1 - ty1
                        lx2 = ix2 - tx1
                        ly2 = iy2 - ty1

                        tcx = (lx1 + lx2) / (2.0 * TILE_SIZE)
                        tcy = (ly1 + ly2) / (2.0 * TILE_SIZE)
                        tbw = (lx2 - lx1) / float(TILE_SIZE)
                        tbh = (ly2 - ly1) / float(TILE_SIZE)

                        if 0.0 <= tcx <= 1.0 and 0.0 <= tcy <= 1.0 and tbw > 0.0 and tbh > 0.0:
                            tile_labels.append(f"{cls_id} {tcx:.6f} {tcy:.6f} {tbw:.6f} {tbh:.6f}")

            with open(tile_lbl_out, "w") as tlf:
                if tile_labels:
                    tlf.write("\n".join(tile_labels) + "\n")
                    positive_tiles += 1
                else:
                    negative_tiles += 1

        if (img_idx + 1) % 250 == 0 or (img_idx + 1) == len(extracted_imgs):
            print(f"  Tiled [{img_idx+1:4d}/{len(extracted_imgs)}] radiographs ({total_tiles_generated} tiles)")

    elapsed = time.time() - t0
    summary = {
        "source_dataset": "Tufts Dental Database (1,000 OPGs)",
        "destination_directory": str(DERIVED_DIR),
        "total_radiographs": total_extracted,
        "normal_healthy_opgs": normal_cases,
        "pathological_opgs": pathological_cases,
        "total_tiles_generated": total_tiles_generated,
        "positive_tiles": positive_tiles,
        "negative_tiles": negative_tiles,
        "class_breakdown": {
            "Apical_periodontitis (Class 7)": class_counts[7],
            "Impacted_tooth (Class 6)": class_counts[6],
            "Bone_resorbtion (Class 5)": class_counts[5]
        },
        "tile_resolution": f"{TILE_SIZE}x{TILE_SIZE}",
        "tiling_stride": STRIDE,
        "elapsed_seconds": round(elapsed, 1)
    }

    summary_file = DERIVED_DIR / "tufts_dataset_summary.json"
    with open(summary_file, "w") as f:
        json.dump(summary, f, indent=2)

    print("\n" + "=" * 80)
    print(" 🌟 TUFTS ALIGNMENT & TILING PIPELINE COMPLETED")
    print("=" * 80)
    print(f" Total Radiographs Processed : {total_extracted}")
    print(f" Total 640x640 Tiles Sliced  : {total_tiles_generated}")
    print(f"   - Positive Pathology Tiles: {positive_tiles}")
    print(f"   - Negative Background Tiles: {negative_tiles}")
    print(f" Total Annotations Mapped    : {total_annotations_mapped}")
    print(f" Time Taken                  : {elapsed:.1f} seconds (~{elapsed/60:.1f} min)")
    print(f" Summary Record Saved to     : {summary_file}")
    print("=" * 80)


if __name__ == "__main__":
    main()
