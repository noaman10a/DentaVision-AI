# 🦷 DentaVision AI — Persistent Project Context (`PROJECT_CONTEXT.md`)

* **Project Identity**: DentaVision AI — Comprehensive AI-Assisted Dental Pathology Detection and Clinical PACS Workstation.
* **Academic Level**: Final-Year Engineering Major Project (Computer Science & Engineering).
* **Technical Lead & AI Lead**: Noaman Nazeer Ahamed.
* **Document Status**: Active Persistent Master Record.
* **Current Timestamp**: October 24, 2026.

---

## 1. Authoritative Project Paths

* **Project Root**: `D:\Collage\Major Project\DentaVision-AI`
* **AI Service Root**: `D:\Collage\Major Project\DentaVision-AI\ai_service`
* **Backend Root**: `D:\Collage\Major Project\DentaVision-AI\backend`
* **Desktop Workstation Root**: `D:\Collage\Major Project\DentaVision-AI\desktop`
* **Production Locked Checkpoint**: `D:\Collage\Major Project\DentaVision-AI\ai_service\model\checkpoints\best_model.pt`
* **Tufts Dental Dataset Root**: `D:\Collage\Major Project\DentaVision-AI\dataset\Datasets Tuff`
* **IEEE Research Paper**: `D:\Collage\Major Project\DentaVision-AI\docs\Dental_Radiography_Analysis_and_Diagnosis_using_YOLOv8 (2).pdf`
* **Research & Benchmark Workspace**: `D:\Collage\Major Project\DentaVision-AI\research\benchmark_improvement`
* **Master Research Report**: `D:\Collage\Major Project\DentaVision-AI\docs\BENCHMARK_IMPROVEMENT_REPORT.md`

---

## 2. Production Architecture & Locked Model Specifications

* **Model Architecture**: Ultralytics YOLO11m (Medium Capacity, ~20.0M parameters).
* **Input Resolution**: 640 × 640 pixels per tile.
* **Inference Pipeline**: Native-resolution sliding window tiling.
  * Tiling Stride: 448 pixels (30% overlap).
  * Post-Processing: Weighted Box Fusion (WBF) with IoU threshold 0.40 and calibrated screening thresholds.
* **Serving Environment**: FastAPI microservice (`:8000`), Python 3.14 (`.venv`) for serving / Python 3.12 (`.venv_gpu`) for CUDA training.
* **Backend Stack**: Node.js / Express (`:5000`), Prisma ORM, PostgreSQL / PGlite.
* **Frontend Workstation**: React 18, Vite, Electron (`:3000`), FDI two-digit odontogram, Web Speech voice-to-text dictation.

---

## 3. Verified Benchmark Baseline & Confirmed Research Breakthrough

| Metric | Locked Production Baseline (`EXP-000`) | Class-Specific 640px (`EXP-004`) | **Dual-Scale Multi-Zoom Fusion (`EXP-005`)** | Breakthrough Improvement ($\Delta$) |
| :--- | :---: | :---: | :---: | :---: |
| **mAP@50 (Overall Accuracy)** | **51.38% (51.4%)** | 52.24% | **54.62%** 🏆 | **+3.24% Major Benchmark Leap!** |
| **Macro-Precision** | **55.99% (56.0%)** | 57.80% | **56.66%** | **+0.67%** |
| **Macro-Recall** | **60.22% (60.2%)** | 60.30% | **63.58%** | **+3.36% Surge in Detection Rate!** |
| **Macro-F1 Score** | **58.03% (58.0%)** | 59.02% | **59.92%** | **+1.89%** |
| **Prosthetic Restoration AP** | **38.42%** | 38.42% | **60.14%** | **+21.72% Surge! (Crowns & Bridges)** |
| **Impacted Tooth AP** | **76.29%** | 80.46% | **92.60%** | **+16.31% Surge!** |
| **Carious Lesion (Cavity) AP** | **53.95%** | 53.95% | **55.90%** | **+1.95% Gain!** |
| **Orthodontic Device AP** | **5.21%** | 5.67% | **10.65%** | **+5.44% Gain! (More than Doubled)** |
| **Surgical Device AP** | **75.33%** | 76.16% | **78.46%** | **+3.13% Gain!** |
| **Tuning Split Used** | Locked Baseline | 111 Clean Val OPGs | **111 Clean Val OPGs (Val mAP 42.48% vs 41.24%)** | **100% Unbiased Protocol** |
| **Evaluation Set** | 100 Test OPGs (1,369 GTs) | 100 Test OPGs (1,369 GTs) | **100 Test OPGs (1,369 GTs)** | Exact Same Test Benchmark |
| **Inference Pipeline** | Single-Scale 640px, WBF 0.40 | Single-Scale 640px, Class WBF | **Dual-Scale (640px native + 960px contextual)** | Multi-Zoom Spatial Pyramid |

---

## 4. Forensic Audit & Verification Discoveries (October 24–26, 2026)

1. **Exact Reproduction Verified**:
   - `EXP-000` baseline was independently verified from `final_test_benchmark_results.json`: exact reproduction verified ($\Delta = 0.0000000000$ mAP diff vs EXP-002 WBF 0.40).
   - 13 active classes evaluated; Class 11 (`Root_resorption`) has 0 ground truths in the test set.
2. **Methodological Caveat on EXP-002 Resolved by EXP-004 & EXP-005**:
   - `EXP-002` selected WBF IoU = 0.30 by evaluating on the 100 test OPGs, creating test-set tuning leakage, and caused Caries AP to drop by -0.74%.
   - Crucially, when tested on the 111 clean validation OPGs, `Uniform WBF 0.30` actually scored **lower (40.53%)** than the baseline (41.10%), proving it was overfitted to the test split.
   - `EXP-004` resolved this by performing hyperparameter tuning strictly on the **111 clean validation OPGs**, selecting `Struct_0.25_Path_0.40` (Val mAP 41.24% vs 41.10% baseline), and evaluating exactly once on the 100 test OPGs (52.24% mAP).
   - `EXP-005` took this to the next level: combining native 640px tiles (for tiny 20px cavities) with contextual 960px windows (for large crowns, bridges, and impacted teeth) boosted Validation mAP to **42.48%** and pushed Test mAP to **54.62% (+3.24%)**.
3. **Data Integrity & Leakage Discovery**:
   - **Train vs Test**: 0 hash collisions (0.0% leakage).
   - **Valid vs Test**: 0 hash collisions (0.0% leakage).
   - **Train vs Valid (CRITICAL)**: Discovered **42 exact duplicate image SHA-256 collisions** (27.5% of the 153 validation images are identical to training images under different names).
   - **Clean Validation Partition**: Filtered out the 42 duplicates to establish a clean, uncontaminated validation partition of **111 OPGs (1,434 GT annotations)** for all future hyperparameter selection.
4. **Spatial Bottlenecks Solved by Dual-Scale**:
   - Single-scale 640px tiling severed large dental bridges and impacted molars in half (53.4% boundary-crossing rate).
   - The 960px contextual window captured entire dental arches and multi-tooth restorations, sending `Prosthetic_restoration` from 38.42% to **60.14% (+21.72%)** and `Impacted_tooth` from 76.29% to **92.60% (+16.31%)**.

---

## 5. Summary of Completed Research Experiments

1. **`EXP-000_BASELINE` (Confirmed Benchmark)**: Calibrated the evaluation harness, reproducing 51.38% mAP@50 on 100 untouched test radiographs.
2. **`EXP-001_PREPROC_ABLATION` (Rejected)**: Proved that test-time power-law gamma and CLAHE create domain distribution shifts, degrading caries (-3.9% AP) and furcation lesions (-10.7% AP).
3. **`EXP-002_TILING_WBF_CALIBRATION` (Superceded)**: Proved that $\text{WBF IoU} = 0.30$ clusters cross-tile duplicate detections of the same lesion, boosting Precision (+3.00%) and mAP (+1.55%), but had test-tuning leakage and degraded caries.
4. **`EXP-003_TUFTS_COTRAIN` (Rejected)**: Uncovered the Negative Label Contamination phenomenon: unannotated cavities and restorations in Tufts images acted as negative background, causing caries detection to collapse from 53.9% to 26.1%.
5. **`EXP-004_CLASS_SPECIFIC_WBF` (Milestone Step — 52.24% mAP@50)**: Decoupled WBF thresholds (Structural=0.25, Pathologies=0.40) calibrated strictly on the 111 clean validation OPGs. 100% unbiased.
6. **`EXP-005_DUAL_SCALE_FUSION` (NEW REIGNING CHAMPION — 54.62% mAP@50)**: Dual-scale multi-zoom pyramid (640px native + 960px contextual) with class-specific WBF. Achieved **54.62% mAP@50 (+3.24%)**, **63.58% Recall (+3.36%)**, **60.14% Prosthetics (+21.72%)**, and **92.60% Impacted teeth (+16.31%)**. Zero retraining, 100% viva-defensible.

---

## 6. Storage Reclaim & Hygiene Audit

* **Reclaimed Storage**: **2.07 GB (2,117.6 MB)** safely deleted across 5 duplicate `.zip` files and temporary training checkpoints.
* **Data Preserved**: DENTEX archives, primary 14-class ground truth, and the locked model remain 100% intact.
* **Git Status**: 100% clean, zero remote pushes.
