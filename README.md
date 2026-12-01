# 🦷 DentaVision AI

> **AI-Assisted Dental Clinic Management & Panoramic Radiograph Pathology Detection System**  
> *Final-Year Computer Science & Engineering Major Project (2026)*

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![AI Engine](https://img.shields.io/badge/AI%20Engine-FastAPI%20%2B%20YOLO11m-009688?logo=fastapi)](ai_service/api/main.py)
[![Backend](https://img.shields.io/badge/Backend-Express%20%2B%20TypeScript%20%2B%20Prisma-68a063?logo=nodedotjs)](backend/package.json)
[![Desktop UI](https://img.shields.io/badge/Desktop-Electron%20%2B%20React%2018-61dafb?logo=react)](desktop/package.json)

**DentaVision AI** is an end-to-end dental clinic workstation that combines **Electronic Health Records (EHR)** with a **local deep-learning radiograph analyzer** for Orthopantomograms (OPGs).  

Designed around a strict **Human-in-the-Loop (HITL)** workflow, the AI detects 14 dental conditions and anatomical landmarks locally on the clinic PC, while the dentist retains full authority to **Confirm**, **Modify**, or **Reject** every detection before generating a clinical report.

---

## 📋 Table of Contents
- [Why DentaVision AI?](#-why-dentavision-ai)
- [Core Clinical Features](#-core-clinical-features)
- [System Architecture](#-system-architecture)
- [AI Pipeline & Verified Benchmarks](#-ai-pipeline--verified-benchmarks)
- [Repository Structure](#-repository-structure)
- [Quick Start](#-quick-start)
- [Verification & Tests](#-verification--tests)
- [Credits & Original Author](#credits--original-author)

---

## 💡 Why DentaVision AI?

1. **Fragmented Clinic Tools:** Dental imaging software and patient records usually live in separate applications with no diagnostic assistance.
2. **Micro-Pathologies Vanish in Standard AI Models:** Panoramic dental X-rays average `~2,800 × 1,400 px`. Shrinking the entire scan to `640 × 640` erases tiny interproximal cavities, while simple single-scale tiling cuts large crowns, bridges, and wisdom teeth across patch boundaries (`53.4%` truncation rate).
3. **Privacy-First Local Inference:** Radiographs are analyzed on-premise via a local Python service rather than sent to external third-party AI APIs.

---

## ✨ Core Clinical Features

| Module | What It Does |
| :--- | :--- |
| **Reception & Triage Desk** | Patient intake registration (`PT-YYYY-NNNN`), instant multi-field search, and live clinic queue tracking (*Waiting*, *In Consultation*, *X-Ray Ready*). |
| **Doctor OPG Workspace** | Interactive HTML5 radiograph viewer with zoom, pan, brightness/contrast controls, odontogram visualization, and toggleable AI bounding boxes. |
| **Human-in-the-Loop Review** | Clinician reviews each candidate finding — **Confirm**, **Modify** (FDI tooth `#11–#48` or label), or **Reject** — ensuring zero autonomous diagnosis. |
| **Voice-Assisted Prescriptions** | Structured medication builder integrated with live speech-to-text dictation and clinical presets. |
| **Diagnostic Reports & Audit Trail** | One-click printable radiology reports combining confirmed AI findings, doctor notes, and a chronological clinical activity log. |
| **Standalone AI Demo UI** | Built-in browser demo at `http://127.0.0.1:8000/demo` to upload or test OPG radiographs directly against the FastAPI engine. |

---

## 🏛️ System Architecture

DentaVision AI runs as a **3-tier hybrid workstation** so clinical workflows stay responsive and X-rays stay local:

```text
                ┌──────────────────────────────────────────┐
                │   Desktop App (Electron 29 + React 18)   │
                │         Vite Dev / Production UI         │
                └────────────────────┬─────────────────────┘
                                     │
              ┌──────────────────────┴──────────────────────┐
              ▼                                             ▼
┌────────────────────────────┐               ┌────────────────────────────┐
│  Local AI Service (:8000)  │               │   Backend API (:5000)      │
│  Python • FastAPI • Torch  │◄── AI Proxy ──│  Node.js • Express • TS    │
│  YOLO11m + Dual-Scale WBF  │               │  Prisma ORM (14 Models)    │
└────────────────────────────┘               └──────────────┬─────────────┘
                                                            ▼
                                             ┌────────────────────────────┐
                                             │   PostgreSQL / Supabase    │
                                             │   EHR Records & Storage    │
                                             └────────────────────────────┘
```

---

## 🔬 AI Pipeline & Verified Benchmarks

The production predictor ([`ai_service/inference/predictor.py`](ai_service/inference/predictor.py)) uses a **Dual-Scale Multi-Tile Vision Pyramid** built on locked **YOLO11m** weights ([`best_model.pt`](ai_service/model/checkpoints/best_model.pt)):

1. **Scale 1 (Micro Detail):** `640 × 640` native patches (`stride = 448`) preserve tiny enamel caries and periapical lesions without downsampling.
2. **Scale 2 (Macro Context):** `960 × 960` contextual patches (`stride = 672`, resized to `640 × 640`) keep full crowns, multi-unit bridges, and impacted molars intact across tile boundaries.
3. **Class-Specific Weighted Box Fusion (WBF):** Merges multi-scale boxes using `IoU = 0.25` for large structural anatomy/devices and `IoU = 0.40` for focal pathologies, followed by quadrant-based **FDI tooth numbering** (`#11–#48`).

### Benchmark Results (100 Untouched Test OPGs · 1,369 Ground Truths · 0% Leakage)

| Pipeline Variant | mAP@50 | Recall | Precision | Key Highlights |
| :--- | :---: | :---: | :---: | :--- |
| **Baseline** (`EXP-000`, 640px Tiled) | `51.38%` | `60.22%` | `55.99%` | Locked production weights baseline |
| **Class-Specific WBF** (`EXP-004`) | `52.24%` | `60.30%` | `57.80%` | Dental Implant `+5.72%`, Impacted Tooth `+4.17%` |
| **Minority Fine-Tuning** (`EXP-006`, *Eliminated*) | `45.44%` | `57.83%` | `38.96%` | Caused false-positive explosion on isolated tiles (`-9.18%` vs EXP-005) |
| **Dual-Scale Pyramid** (`EXP-005`, **Deployed**) | **`54.62%`** | **`63.58%`** | **`56.66%`** | Prosthetic crowns `38.42% → 60.14%`, Impacted teeth `76.29% → 92.60%` |
| **Bilateral Symmetry TTA** (`EXP-007`, Research) | **`54.63%`** | `63.38%` | `56.42%` | All-time high Caries (`56.68%`) & Prosthetics (`61.35%`) |

> Deep-dive reports: See [`docs/BENCHMARK_IMPROVEMENT_REPORT.md`](docs/BENCHMARK_IMPROVEMENT_REPORT.md), [`FINAL_MODEL_SELECTION.md`](FINAL_MODEL_SELECTION.md), and reproducible scripts in [`research/benchmark_improvement/`](research/benchmark_improvement/).

---

## 📁 Repository Structure

```text
DentaVision-AI/
├── ai_service/          # FastAPI REST service, Dual-Scale YOLO11m predictor, preprocessing & PyTest suite
├── backend/             # Express + TypeScript API, Prisma ORM schema/seeds, Supabase storage & Vitest suite
├── database/            # SQL and database setup assets
├── desktop/             # Electron 29 + React 18 clinical workstation UI & Vite build config
├── docs/                # Benchmark optimization report, engineering specs & architecture docs
├── research/            # Controlled benchmark experiments (EXP-001 to EXP-007) & audit logs
├── scripts/             # Workstation startup scripts (.ps1 / .bat)
├── shared/              # Shared cross-service contracts and utilities
├── start_all_services.bat
├── VERSION_1_INSTALLATION_AND_TESTING_GUIDE.md
└── LICENSE
```

---

## 🚀 Quick Start

### Prerequisites
* **Windows 10/11** (64-bit)
* **Python 3.10+** (`.venv` or `.venv_gpu` with PyTorch & Ultralytics installed)
* **Node.js 18+** and **npm 9+**

### Option A: Test the AI Radiograph Demo Only (Fastest)
Set up a Python virtual environment, launch the local FastAPI AI server, and open the built-in browser demo:

```powershell
# From the DentaVision-AI root directory
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r ai_service\requirements.txt
.\.venv\Scripts\python.exe ai_service\run_server.py
```
*(Or use `.\.venv_gpu\Scripts\python.exe ai_service\run_server.py` if you already provisioned a CUDA GPU environment.)*  
Then open **`http://127.0.0.1:8000/demo`** (or interactive Swagger docs at `http://127.0.0.1:8000/docs`).

### Option B: Launch the Full 3-Tier Workstation
Double-click [`start_all_services.bat`](start_all_services.bat) or run the three tiers manually in separate terminals:

```powershell
# 1. Local AI Service (Port 8000)
.\scripts\start_ai_service.ps1

# 2. Backend API Server (Port 5000)
cd backend; npm install; npm run dev

# 3. Desktop Application (Electron + React)
cd desktop; npm install; npm run electron:dev
```

> For database setup, Prisma migrations, demo logins, and full troubleshooting, see [`VERSION_1_INSTALLATION_AND_TESTING_GUIDE.md`](VERSION_1_INSTALLATION_AND_TESTING_GUIDE.md).

---

## 🧪 Verification & Tests

```powershell
# 1. AI Service unit tests (preprocessing, predictor, dataset tools, trainer)
.\.venv\Scripts\python.exe -m pytest ai_service/tests -v

# 2. Backend schema validation tests (Vitest)
cd backend; npm run test:unit

# 3. Desktop React + Vite production bundle check
cd desktop; npm run build
```

---

### Credits & Original Author

This project was originally architected and developed by **Noaman Nazeer Ahamed (@noaman10a)**.

- **Original Author:** Noaman Nazeer Ahamed
- **GitHub:** https://github.com/noaman10a
- **Copyright:** © 2026 Noaman Nazeer Ahamed
- **License:** [MIT License](LICENSE)

This project is distributed under the MIT License. Anyone redistributing or creating derivative works must retain the original copyright notice and license terms in accordance with the MIT License.

#### Team Acknowledgments
Built for the Final-Year Computer Science & Engineering Major Project (2026) with valued contributions from:
- **Twahir Mohammed** — *Backend & Cloud Lead* (Express/TypeScript API, 14-table PostgreSQL Prisma schema, Supabase integration, AI proxy controller)
- **Sneha Sahadevan** — *Frontend & Desktop UI Lead* (Electron desktop shell, React 18 workstation, interactive OPG canvas, Doctor Review Drawer, diagnostic reports)
- **Soha Parveen** — *AI Microservice Lead* (FastAPI REST engine, Pydantic contracts, service lifecycle management, API tests)
