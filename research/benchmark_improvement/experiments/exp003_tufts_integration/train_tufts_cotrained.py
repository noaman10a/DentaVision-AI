"""
DentaVision AI — Experiment EXP-003: Training YOLO11m on Gold + Tufts Co-Trained Dataset
========================================================================================
Hypothesis:
  Fine-tuning YOLO11m on the balanced co-training dataset (16,200 train tiles, 2,082 val tiles)
  incorporating 442 expert Tufts Periapical annotations and 2,500 verified healthy background tiles
  will strengthen periapical lesion representations and penalize alveolar bone false positives,
  pushing the test benchmark past 52.93% mAP@50.

Safety:
  - 100% isolated inside research/benchmark_improvement/experiments/exp003_tufts_integration/
  - Zero modification to production weights best_model.pt
  - Zero git push.
"""

import os
import sys
import time
import json
import torch
from pathlib import Path
from ultralytics import YOLO

PROJECT_ROOT = Path("d:/Collage/Major Project/DentaVision-AI")
YAML_PATH = PROJECT_ROOT / "research/benchmark_improvement/derived_datasets/co_train_gold_tufts/tufts_cotrain.yaml"
START_WEIGHTS = PROJECT_ROOT / "ai_service/model/checkpoints/step4_batch3_best.pt"
EXP_DIR = PROJECT_ROOT / "research/benchmark_improvement/experiments/exp003_tufts_integration"
RUNS_DIR = EXP_DIR / "runs"


def main():
    print("=" * 85)
    print(" 🚀 EXPERIMENT EXP-003: LAUNCHING YOLO11m CO-TRAINING ON GOLD + TUFTS")
    print("=" * 85)

    if not YAML_PATH.exists():
        print(f"❌ Error: Dataset YAML not found at {YAML_PATH}")
        return

    device = 0 if torch.cuda.is_available() else "cpu"
    gpu_name = torch.cuda.get_device_name(0) if device == 0 else "CPU"
    print(f" Hardware Device : {device} ({gpu_name})")
    print(f" Initial Weights : {START_WEIGHTS}")
    print(f" Dataset YAML    : {YAML_PATH}")
    print(f" Output Project  : {RUNS_DIR}")
    print()

    # Load starting checkpoint (YOLO11m)
    model = YOLO(str(START_WEIGHTS) if START_WEIGHTS.exists() else "yolo11m.pt")

    t0 = time.time()
    # Execute 15-epoch co-training run
    results = model.train(
        data=str(YAML_PATH),
        epochs=15,
        patience=5,
        imgsz=640,
        batch=8,
        workers=2,
        device=device,
        optimizer="SGD",
        lr0=0.005,
        lrf=0.01,
        momentum=0.937,
        weight_decay=0.0005,
        warmup_epochs=1.5,
        box=7.5,
        cls=0.5,
        dfl=1.5,
        degrees=5.0,
        translate=0.1,
        scale=0.2,
        fliplr=0.5,
        flipud=0.0,
        mosaic=0.5,
        project=str(RUNS_DIR),
        name="exp003_yolo11m_tufts_cotrain",
        exist_ok=True,
        seed=42,
        verbose=True
    )

    elapsed = time.time() - t0
    best_weights = RUNS_DIR / "exp003_yolo11m_tufts_cotrain/weights/best.pt"
    print("\n" + "=" * 85)
    print(" 🏆 EXP-003 TRAINING COMPLETED SUCCESSFULLY")
    print("=" * 85)
    print(f" Total Training Time : {elapsed:.1f}s (~{elapsed/60:.1f} min)")
    print(f" Best Weights Saved  : {best_weights} (Exists: {best_weights.exists()})")
    print("=" * 85)


if __name__ == "__main__":
    main()
