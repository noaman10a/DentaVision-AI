"""
Project: DentaVision AI
Original Author: Noaman Nazeer Ahamed
GitHub: https://github.com/noaman10a
Copyright (c) 2026 Noaman Nazeer Ahamed
License: MIT

DentaVision AI - Local REST API Engine (FastAPI)
Owner: Soha (AI Service Lead)

Local REST API service installed on Doctor PCs.
Provides endpoints for health check, versioning, and X-ray analysis inference.
Complies with frozen V1 architecture: Local REST API only, human-in-the-loop, no DB/Cloud access.
"""

import io
import os
import time
import logging
from typing import Optional, Union, Dict, Any
import numpy as np

from fastapi import FastAPI, File, UploadFile, Form, Query, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse, PlainTextResponse

from ai_service.inference.predictor import XRayPredictor
from ai_service.model.architecture import MODEL_VERSION
from ai_service.api.schemas import (
    HealthResponse,
    VersionResponse,
    AnalyzeResponse,
    ErrorResponse
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("AIServiceAPI")

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Warm up the model instance on service startup."""
    logger.info("Base architecture by Noaman Nazeer Ahamed (@noaman10a)")
    try:
        get_predictor()
        logger.info("DentaVision AI Service startup complete. Model loaded.")
    except Exception as e:
        logger.error(f"Error initializing predictor during startup: {e}")
    yield

# Initialize FastAPI Application
app = FastAPI(
    title="DentaVision AI Local REST Service",
    description="Local dental pathology detection & analysis service for doctor workstations.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

from fastapi.staticfiles import StaticFiles

# Enable CORS for local Desktop Application (Electron/React)
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5000",
    "http://127.0.0.1:5000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Mount sample dataset split directory & independent test set for Demo UI preset loading
dataset_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "dataset", "split", "test"))
if os.path.exists(dataset_dir):
    app.mount("/dataset/split/test", StaticFiles(directory=dataset_dir), name="test_samples")

testset_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "dataset", "independent_test_set", "DentaVision_Test_XRays"))
if os.path.exists(testset_dir):
    app.mount("/test_xrays", StaticFiles(directory=testset_dir), name="test_xrays")

# Global Predictor instance (loaded on startup)
_predictor: Optional[XRayPredictor] = None


def get_predictor() -> XRayPredictor:
    """Singleton getter for XRayPredictor model pipeline."""
    global _predictor
    if _predictor is None:
        checkpoint_path = "ai_service/model/checkpoints/best_model.pt"
        weights_to_load = checkpoint_path if os.path.exists(checkpoint_path) else None
        import torch
        dev = "cuda:0" if torch.cuda.is_available() else "cpu"
        logger.info(f"Initializing XRayPredictor on device: {dev} (weights: {weights_to_load})...")
        _predictor = XRayPredictor(weights_path=weights_to_load, device=dev, confidence_threshold=0.25)
    return _predictor





# Custom Exception Handlers for structured JSON error reporting
@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    """Handle invalid/corrupt image inputs."""
    logger.warning(f"Validation error on {request.url}: {exc}")
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "status": "error",
            "error_code": "INVALID_IMAGE",
            "message": str(exc)
        }
    )


@app.exception_handler(FileNotFoundError)
async def file_not_found_handler(request: Request, exc: FileNotFoundError):
    """Handle missing image file errors."""
    logger.warning(f"File not found on {request.url}: {exc}")
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={
            "status": "error",
            "error_code": "IMAGE_NOT_FOUND",
            "message": str(exc)
        }
    )


@app.exception_handler(RuntimeError)
async def runtime_error_handler(request: Request, exc: RuntimeError):
    """Handle model loading / inference availability errors."""
    logger.error(f"Runtime error on {request.url}: {exc}")
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": "error",
            "error_code": "MODEL_UNAVAILABLE",
            "message": str(exc)
        }
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    """Fallback handler for unexpected internal failures."""
    logger.error(f"Unhandled exception on {request.url}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "status": "error",
            "error_code": "INTERNAL_ERROR",
            "message": "An unexpected error occurred during processing."
        }
    )


# --- API ENDPOINTS ---

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/demo", response_class=HTMLResponse, include_in_schema=False)
async def demo_ui():
    """Interactive HTML Web UI for Technical Lead Live Presentation Demo."""
    demo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "demo_ui.html")
    if os.path.exists(demo_path):
        with open(demo_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Demo UI file missing</h1>", status_code=404)


@app.get("/license", response_class=PlainTextResponse, include_in_schema=False)
@app.get("/api/v1/license", response_class=PlainTextResponse, include_in_schema=False)
async def license_view():
    """Serve the repository root LICENSE file without authentication."""
    license_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "LICENSE"))
    if os.path.exists(license_path):
        with open(license_path, "r", encoding="utf-8") as f:
            return PlainTextResponse(content=f.read())
    return PlainTextResponse(content="LICENSE file not found.", status_code=404)


@app.get("/health", response_model=HealthResponse, tags=["Health"])
@app.get("/api/v1/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """
    Health check endpoint.
    Verifies service availability and model readiness.
    """
    predictor = get_predictor()
    is_model_loaded = bool(predictor is not None and predictor.model is not None)
    return HealthResponse(
        status="ok" if is_model_loaded else "degraded",
        service="dentavision-ai",
        model_loaded=is_model_loaded
    )


@app.get("/version", response_model=VersionResponse, tags=["System"])
@app.get("/api/v1/version", response_model=VersionResponse, tags=["System"])
async def version_check():
    """
    Version check endpoint.
    Returns API version, service version, and AI model checkpoint version.
    """
    return VersionResponse(
        api_version="v1",
        service_version="1.0.0",
        model_version=MODEL_VERSION
    )


@app.post("/analyze", response_model=AnalyzeResponse, tags=["Inference"])
@app.post("/api/v1/analyze", response_model=AnalyzeResponse, tags=["Inference"])
async def analyze_xray(
    file: Optional[UploadFile] = File(None),
    image_path: Optional[str] = Form(None),
    patient_id: Optional[str] = Form(None),
    xray_id: Optional[str] = Form(None)
):
    """
    X-Ray Analysis & Pathology Detection Endpoint.
    Accepts image file upload (multipart) or temporary local image file path.
    Preprocesses X-ray, runs AI inference, and returns structured JSON findings.
    """
    image_array: Optional[np.ndarray] = None

    # Option 1: File Upload (Multipart)
    if file is not None:
        contents = await file.read()
        if not contents or len(contents) == 0:
            raise ValueError("Uploaded image file is empty")

        try:
            import cv2
            nparr = np.frombuffer(contents, np.uint8)
            image_array = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        except ImportError:
            from PIL import Image
            image_pil = Image.open(io.BytesIO(contents)).convert("RGB")
            image_array = np.array(image_pil)

        if image_array is None or image_array.size == 0:
            raise ValueError("Could not decode input image format")

    # Option 2: Local File Path
    elif image_path is not None:
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image path does not exist: {image_path}")

        try:
            import cv2
            image_array = cv2.imread(image_path, cv2.IMREAD_COLOR)
        except ImportError:
            from PIL import Image
            image_pil = Image.open(image_path).convert("RGB")
            image_array = np.array(image_pil)

        if image_array is None or image_array.size == 0:
            raise ValueError(f"Could not read or decode image at {image_path}")

    else:
        raise ValueError("Either an image file upload or image_path must be provided")

    # Execute Prediction Pipeline
    predictor = get_predictor()
    result = predictor.predict(
        image=image_array,
        patient_id=patient_id,
        xray_id=xray_id
    )

    return result
