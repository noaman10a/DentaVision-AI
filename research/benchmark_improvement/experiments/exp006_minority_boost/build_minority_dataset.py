"""
DentaVision AI — EXP-006: Balanced Minority Tile Dataset Builder
================================================================
Constructs a focused, class-balanced training split from the 13,018 gold tiles:
- Retains 100% of all tiles containing minority/hard classes:
    Class 5 (Bone Resorption), Class 9 (Furcation Lesion),
    Class 10 (Apical Surgery), Class 12 (Orthodontic Device),
    Class 7 (Apical Periodontitis), Class 8 (Root Fragment)
- Samples a balanced representation of majority classes (Fillings, Implants, Endodontics)
  and negative background tiles.
- Total size: ~4,500 tiles (fits 5 epochs in ~12-14 minutes on RTX 3050 GPU).
- Destination: research/benchmark_improvement/experiments/exp006_minority_boost/dataset/
"""

import os
import shutil
import random
from pathlib import Path
from collections import defaultdict

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
SRC_TILES = PROJECT_ROOT / "dataset/split/tiled_gold_dataset"
EXP_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp006_minority_boost"
DST_DATASET = EXP_DIR / "dataset"

# Target classes that need boosted representation
HARD_MINORITY_CLASSES = {5, 7, 8, 9, 10, 11, 12}

def main():
    print("=" * 75)
    print(" 🛠️ EXP-006: BUILDING BALANCED MINORITY TILE DATASET")
    print("=" * 75)
    random.seed(42)

    src_train_imgs = SRC_TILES / "train/images"
    src_train_lbls = SRC_TILES / "train/labels"

    dst_train_imgs = DST_DATASET / "train/images"
    dst_train_lbls = DST_DATASET / "train/labels"
    dst_val_imgs = DST_DATASET / "valid/images"
    dst_val_lbls = DST_DATASET / "valid/labels"

    for d in [dst_train_imgs, dst_train_lbls, dst_val_imgs, dst_val_lbls]:
        d.mkdir(parents=True, exist_ok=True)

    # 1. Categorize training tiles
    minority_tiles = []
    other_positive_tiles = []
    empty_tiles = []

    all_lbl_files = list(src_train_lbls.glob("*.txt"))
    print(f"Auditing {len(all_lbl_files)} training tiles...")

    for lbl_p in all_lbl_files:
        lines = [l.strip().split() for l in open(lbl_p).readlines() if len(l.strip().split()) >= 5]
        stem = lbl_p.stem
        img_p = src_train_imgs / f"{stem}.jpg"
        if not img_p.exists():
            img_p = src_train_imgs / f"{stem}.png"
            if not img_p.exists():
                continue

        if not lines:
            empty_tiles.append((img_p, lbl_p))
        elif any(int(l[0]) in HARD_MINORITY_CLASSES for l in lines):
            minority_tiles.append((img_p, lbl_p))
        else:
            other_positive_tiles.append((img_p, lbl_p))

    print(f"  Minority Disease Tiles : {len(minority_tiles)} (100% kept)")
    print(f"  Other Positive Tiles   : {len(other_positive_tiles)}")
    print(f"  Empty Background Tiles : {len(empty_tiles)}")

    # Sample 2,500 other positive tiles and 800 background tiles to ensure majority classes (Caries, Fillings, Endo) stay strong
    sampled_others = random.sample(other_positive_tiles, min(2500, len(other_positive_tiles)))
    sampled_empty = random.sample(empty_tiles, min(800, len(empty_tiles)))

    final_train_tiles = minority_tiles + sampled_others + sampled_empty
    random.shuffle(final_train_tiles)
    print(f"  --> Final Balanced Train Set: {len(final_train_tiles)} tiles")

    # Copy files
    print("Copying training tiles...")
    for img_p, lbl_p in final_train_tiles:
        shutil.copy2(img_p, dst_train_imgs / img_p.name)
        shutil.copy2(lbl_p, dst_train_lbls / lbl_p.name)

    # Copy validation tiles directly from gold val
    src_val_imgs = SRC_TILES / "valid/images"
    src_val_lbls = SRC_TILES / "valid/labels"
    print("Copying validation tiles...")
    for p in src_val_imgs.glob("*.*"):
        shutil.copy2(p, dst_val_imgs / p.name)
        lbl_p = src_val_lbls / f"{p.stem}.txt"
        if lbl_p.exists():
            shutil.copy2(lbl_p, dst_val_lbls / lbl_p.name)

    # Create dataset YAML
    yaml_content = f"""# EXP-006: Class-Balanced Minority Boosted Dataset
path: {DST_DATASET.as_posix()}
train: train/images
val: valid/images

nc: 14
names:
  0: "Implant"
  1: "Prosthetic restoration"
  2: "Obturation"
  3: "Endodontic treatment"
  4: "Carious lesion"
  5: "Bone resorbtion"
  6: "Impacted tooth"
  7: "Apical periodontitis"
  8: "Root fragment"
  9: "Furcation lesion"
  10: "Apical surgery"
  11: "Root resorption"
  12: "Orthodontic device"
  13: "Surgical device"
"""
    yaml_path = EXP_DIR / "dataset.yaml"
    with open(yaml_path, "w") as f:
        f.write(yaml_content)
    print(f" Created dataset config at: {yaml_path}")
    print("=" * 75)

if __name__ == "__main__":
    main()
