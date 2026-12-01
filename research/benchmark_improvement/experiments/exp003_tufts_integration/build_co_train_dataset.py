"""
DentaVision AI — Experiment EXP-003: Co-Training Dataset Builder
=================================================================
Combines:
  1. Active Human Gold Tiled Dataset (13,018 train / 1,520 val tiles).
  2. Aligned Tufts Dataset:
       - 2,488 Positive Pathology Tiles (Apical_periodontitis, Impacted_tooth, Bone_resorbtion).
       - 2,500 Calibrated Negative Background Tiles (sound alveolar bone, normal anatomy).
  Total combined training set: ~17,258 train tiles, ~2,268 val tiles.

Output Location:
  research/benchmark_improvement/derived_datasets/co_train_gold_tufts/
"""

import os
import shutil
import random
from pathlib import Path

random.seed(42)

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
GOLD_DIR = PROJECT_ROOT / "dataset/split/tiled_gold_dataset"
TUFTS_TILED_DIR = PROJECT_ROOT / "research/benchmark_improvement/derived_datasets/tufts_aligned_dataset/tiled"
OUT_DIR = PROJECT_ROOT / "research/benchmark_improvement/derived_datasets/co_train_gold_tufts"

OUT_TRAIN_IMG = OUT_DIR / "train/images"
OUT_TRAIN_LBL = OUT_DIR / "train/labels"
OUT_VAL_IMG = OUT_DIR / "val/images"
OUT_VAL_LBL = OUT_DIR / "val/labels"


def main():
    print("=" * 80)
    print(" 🛠️ EXP-003: ASSEMBLING BALANCED CO-TRAINING DATASET")
    print("=" * 80)

    OUT_TRAIN_IMG.mkdir(parents=True, exist_ok=True)
    OUT_TRAIN_LBL.mkdir(parents=True, exist_ok=True)
    OUT_VAL_IMG.mkdir(parents=True, exist_ok=True)
    OUT_VAL_LBL.mkdir(parents=True, exist_ok=True)

    # 1. Copy Gold Standard Dataset
    print("Step 1: Ingesting active Gold Standard tiles...")
    gold_train_imgs = list((GOLD_DIR / "train/images").glob("*.jpg"))
    gold_val_imgs = list((GOLD_DIR / "val/images").glob("*.jpg"))

    print(f"  Copying {len(gold_train_imgs)} gold train tiles...")
    for img_p in gold_train_imgs:
        shutil.copy2(img_p, OUT_TRAIN_IMG / img_p.name)
        lbl_p = GOLD_DIR / "train/labels" / f"{img_p.stem}.txt"
        if lbl_p.exists():
            shutil.copy2(lbl_p, OUT_TRAIN_LBL / lbl_p.name)
        else:
            open(OUT_TRAIN_LBL / f"{img_p.stem}.txt", "w").close()

    print(f"  Copying {len(gold_val_imgs)} gold val tiles...")
    for img_p in gold_val_imgs:
        shutil.copy2(img_p, OUT_VAL_IMG / img_p.name)
        lbl_p = GOLD_DIR / "val/labels" / f"{img_p.stem}.txt"
        if lbl_p.exists():
            shutil.copy2(lbl_p, OUT_VAL_LBL / lbl_p.name)
        else:
            open(OUT_VAL_LBL / f"{img_p.stem}.txt", "w").close()

    # 2. Ingest Tufts Dataset
    print("\nStep 2: Partitioning Tufts positive and calibrated negative tiles...")
    all_tufts_imgs = list((TUFTS_TILED_DIR / "images").glob("*.jpg"))
    tufts_positive = []
    tufts_negative = []

    for img_p in all_tufts_imgs:
        lbl_p = TUFTS_TILED_DIR / "labels" / f"{img_p.stem}.txt"
        if lbl_p.exists() and lbl_p.stat().st_size > 0:
            tufts_positive.append(img_p)
        else:
            tufts_negative.append(img_p)

    print(f"  Found {len(tufts_positive)} positive pathology tiles.")
    print(f"  Found {len(tufts_negative)} negative background tiles.")

    # Select ALL positive tiles + 2,500 random negative tiles
    random.shuffle(tufts_negative)
    selected_tufts_neg = tufts_negative[:2500]
    all_selected_tufts = tufts_positive + selected_tufts_neg
    random.shuffle(all_selected_tufts)

    # 85% train / 15% val split for Tufts
    split_idx = int(0.85 * len(all_selected_tufts))
    tufts_train = all_selected_tufts[:split_idx]
    tufts_val = all_selected_tufts[split_idx:]

    print(f"\n  Adding Tufts tiles to training set: {len(tufts_train)} tiles...")
    for img_p in tufts_train:
        dest_name = f"tufts_{img_p.name}"
        shutil.copy2(img_p, OUT_TRAIN_IMG / dest_name)
        lbl_p = TUFTS_TILED_DIR / "labels" / f"{img_p.stem}.txt"
        dest_lbl = OUT_TRAIN_LBL / f"tufts_{img_p.stem}.txt"
        if lbl_p.exists():
            shutil.copy2(lbl_p, dest_lbl)
        else:
            open(dest_lbl, "w").close()

    print(f"  Adding Tufts tiles to validation set: {len(tufts_val)} tiles...")
    for img_p in tufts_val:
        dest_name = f"tufts_{img_p.name}"
        shutil.copy2(img_p, OUT_VAL_IMG / dest_name)
        lbl_p = TUFTS_TILED_DIR / "labels" / f"{img_p.stem}.txt"
        dest_lbl = OUT_VAL_LBL / f"tufts_{img_p.stem}.txt"
        if lbl_p.exists():
            shutil.copy2(lbl_p, dest_lbl)
        else:
            open(dest_lbl, "w").close()

    # 3. Create YAML config
    yaml_content = f"""# DentaVision AI — EXP-003 Tufts Co-Trained Dataset Configuration
path: {OUT_DIR.resolve().as_posix()}
train: train/images
val: val/images

# 14 Clinical Classes
names:
  0: Implant
  1: Prosthetic_restoration
  2: Obturation
  3: Endodontic_treatment
  4: Carious_lesion
  5: Bone_resorbtion
  6: Impacted_tooth
  7: Apical_periodontitis
  8: Root_fragment
  9: Furcation_lesion
  10: Apical_surgery
  11: Root_resorption
  12: Orthodontic_device
  13: Surgical_device
"""
    yaml_path = OUT_DIR / "tufts_cotrain.yaml"
    with open(yaml_path, "w") as yf:
        yf.write(yaml_content)

    final_train_count = len(list(OUT_TRAIN_IMG.glob("*.jpg")))
    final_val_count = len(list(OUT_VAL_IMG.glob("*.jpg")))

    print("\n" + "=" * 80)
    print(" ✅ CO-TRAINING DATASET ASSEMBLY COMPLETE")
    print("=" * 80)
    print(f" Total Combined Train Tiles : {final_train_count}")
    print(f" Total Combined Val Tiles   : {final_val_count}")
    print(f" Dataset YAML Config        : {yaml_path}")
    print("=" * 80)


if __name__ == "__main__":
    main()
