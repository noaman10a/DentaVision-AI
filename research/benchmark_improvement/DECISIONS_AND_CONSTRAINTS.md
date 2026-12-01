# 🛡️ DentaVision AI — Decisions and Constraints Log (`DECISIONS_AND_CONSTRAINTS.md`)

This document records all governing architectural decisions, operational constraints, and safety policies established for the ongoing research and benchmark improvement phase of DentaVision AI.

---

## 1. Production Model & Checkpoint Protection Policy
* **Decision**: `ai_service/model/checkpoints/best_model.pt` is permanently frozen and locked for final-year engineering submission and viva defense.
* **Rules**:
  1. Never overwrite, retrain, or fine-tune `best_model.pt`.
  2. Never replace YOLO11m with another architecture in the production serving pipeline (`ai_service/api/main.py`, `ai_service/inference/predictor.py`).
  3. Never alter the production inference parameters (stride 448, 640px window, WBF IoU 0.40) in production code.
  4. The production application must remain fully functional and ready for clinical demonstration at all times.

---

## 2. Remote Repository Protection Policy (Zero Git Push)
* **Decision**: From October 24, 2026 onwards, no commits or branches will be pushed to GitHub (`origin/main` or any remote branch) without explicit authorization from the user.
* **Rules**:
  1. All research logs, experimental code, and intermediate checkpoints remain strictly local.
  2. Protect the clean git commit history at [`dcd3b6a`](file:///d:/Collage/Major%20Project/DentaVision-AI).

---

## 3. Experimental Isolation & Sandbox Architecture
* **Decision**: All new benchmark exploration must take place inside dedicated research directories:
  * Research Root: `research/benchmark_improvement/`
  * Experiments Directory: `research/benchmark_improvement/experiments/`
* **Rules**:
  1. Every experiment must have its own isolated configuration, run script, and results folder.
  2. Experimental weights must never be saved into `ai_service/model/checkpoints/`.
  3. A candidate model is strictly a research candidate; it cannot be promoted to production without thorough review and explicit authorization.
  4. If an experiment does not improve upon the baseline, its artifacts can be cleanly deleted without impacting the main project.

---

## 4. Benchmark Preservation & Evaluation Standardization
* **Decision**: The reported benchmark of **51.4% mAP@50**, **60.2% macro-recall**, and **58.0% F1-score** on the 100-OPG independent test set (1,369 ground-truth lesions) is the definitive baseline.
* **Rules**:
  1. All comparative experiments must be evaluated on the exact same 100 independent test set images with identical ground-truth annotations.
  2. Do not select a model on validation data and then report validation metrics as test benchmarks.
  3. Avoid cherry-picking subsets or modifying metric definitions.
  4. If an experiment uses a different evaluation dataset, it must be explicitly labeled as not directly comparable.

---

## 5. Data Leakage Prevention Rules
* **Decision**: Strict patient-level and image-level isolation must be maintained across all datasets.
* **Rules**:
  1. Augmented copies or crops of a radiograph must never appear across both training and evaluation splits.
  2. The 100 independent test set images must never be included in any training set, fine-tuning run, or hyperparameter selection pass.
  3. For Tufts dataset exploration, patient identifiers and normal vs. diseased classifications must be partitioned prior to any tile extraction.

---

## 6. Tufts Dataset Licensing & Provenance
* **Decision**: The Tufts Dental Database was downloaded for non-commercial academic research.
* **Rules**:
  1. Original raw archives in `dataset/Datasets Tuff/` must never be modified or deleted.
  2. Any derived training sets must be generated into isolated experimental folders with full provenance documentation.
  3. Respect academic attribution guidelines when publishing or reporting results.
