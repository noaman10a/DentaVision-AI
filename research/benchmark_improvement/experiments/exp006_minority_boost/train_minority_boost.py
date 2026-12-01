"""
DentaVision AI — EXP-006: Minority-Boosted YOLO11m Fine-Tuning
==============================================================
Fine-tunes the locked production YOLO11m model on the class-balanced
minority tile dataset (8,859 tiles) with:
- Higher classification loss weight (cls=1.5 vs default 0.5)
- Conservative learning rate (lr0=0.002) to prevent catastrophic forgetting
- Training strictly isolated in research/benchmark_improvement/experiments/exp006_minority_boost/runs/
- NEVER modifies or overwrites the locked production checkpoint.
"""

import os
import sys
import time
from pathlib import Path
import torch
from ultralytics import YOLO

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
BASE_CHECKPOINT = PROJECT_ROOT / "ai_service/model/checkpoints/best_model.pt"
EXP_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp006_minority_boost"
DATASET_YAML = EXP_DIR / "dataset.yaml"
RUNS_DIR = EXP_DIR / "runs"

def main():
    print("=" * 80)
    print(" 🚀 EXP-006: STARTING MINORITY-BOOSTED YOLO11m FINE-TUNING")
    print("=" * 80)
    print(f"Base Checkpoint : {BASE_CHECKPOINT} (Locked, Read-Only)")
    print(f"Dataset YAML    : {DATASET_YAML}")
    print(f"Output Runs Dir : {RUNS_DIR}")
    print(f"CUDA Available  : {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"CUDA Device     : {torch.cuda.get_device_name(0)}")
        print(f"VRAM Total      : {torch.cuda.get_device_properties(0).total_memory / (1024**2):.1f} MB")

    assert BASE_CHECKPOINT.exists(), f"Base checkpoint not found at {BASE_CHECKPOINT}"
    assert DATASET_YAML.exists(), f"Dataset YAML not found at {DATASET_YAML}"
    RUNS_DIR.mkdir(parents=True, exist_ok=True)

    # Load pre-trained model
    print("\nLoading pre-trained YOLO11m model...")
    model = YOLO(str(BASE_CHECKPOINT))

    start_time = time.time()

    # Fine-tune model
    print("\nInitiating fine-tuning (5 epochs, batch 8, cls=1.5, lr0=0.002)...")
    results = model.train(
        data=str(DATASET_YAML),
        epochs=5,
        imgsz=640,
        batch=8,
        device=0,
        workers=2,
        optimizer="SGD",
        lr0=0.002,
        lrf=0.1,
        cls=1.5,            # Boost classification penalty on minority errors
        box=7.5,
        dfl=1.5,
        project=str(RUNS_DIR),
        name="exp006_minority_finetune",
        exist_ok=True,
        save=True,
        val=True,
        plots=True,
        verbose=True
    )

    elapsed = time.time() - start_time
    print("=" * 80)
    print(f" ✅ Fine-tuning completed in {elapsed/60:.2f} minutes")
    best_pt = RUNS_DIR / "exp006_minority_finetune/weights/best.pt"
    print(f" Best Checkpoint Saved at: {best_pt}")
    print(f" Checkpoint exists: {best_pt.exists()}")
    print("=" * 80)

if __name__ == "__main__":
    main()
