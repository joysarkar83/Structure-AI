import io
import os
import traceback
import uuid

import cv2
import numpy as np
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image

from config import (
    ALLOWED_EXTENSIONS,
    CORS_ORIGINS,
    COST_TABLE,
    DEFAULT_PIXEL_TO_METER,
    MAX_IMAGE_EDGE,
    MAX_UPLOAD_BYTES,
    PROJECT_ROOT,
    RUNS_DIR,
)
from pipeline.recommender import MATERIAL_SPECS
from pipeline.runner import (
    PipelineValidationError,
    resize_image_if_needed,
    run_analysis_pipeline,
)

RUNS_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="Structure AI",
    description="AI-powered floor plan analysis -> 3D model + engineering report",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/runs", StaticFiles(directory=str(RUNS_DIR)), name="runs")

# In-memory per-run status store for real progress polling
RUN_STATUS: dict[str, dict] = {}


def _decode_and_validate_image(raw_bytes: bytes) -> np.ndarray:
    """Verify image integrity via cv2.imdecode and Pillow."""
    if not raw_bytes:
        raise HTTPException(400, "Uploaded file is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            413,
            f"File exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )

    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        # Fallback check with Pillow to give a clear error or convert unsupported encodings
        try:
            with Image.open(io.BytesIO(raw_bytes)) as pil_img:
                rgb = pil_img.convert("RGB")
                img = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)
        except Exception:
            raise HTTPException(400, "Invalid or corrupted image file.")

    return img


def _execute_run_background(
    run_id: str,
    image_path: str,
    pixel_to_meter: float,
    skip_text_filter: bool,
    debug: bool,
    auto_scale: bool,
):
    def _on_progress(step_idx: int, label: str, pct: int):
        entry = RUN_STATUS.get(run_id)
        if not entry:
            return
        entry["step_index"] = step_idx
        entry["stage"] = label
        entry["progress"] = pct
        if step_idx not in entry["completed_steps"] and step_idx > 0:
            entry["completed_steps"].append(step_idx - 1)

    try:
        result = run_analysis_pipeline(
            image_path=image_path,
            run_id=run_id,
            pixel_to_meter=pixel_to_meter,
            skip_text_filter=skip_text_filter,
            debug=debug,
            auto_scale=auto_scale,
            progress_cb=_on_progress,
        )
        RUN_STATUS[run_id].update({
            "status": "completed",
            "progress": 100,
            "stage": "Analysis Complete",
            "completed_steps": list(range(9)),
            "result": result,
        })
    except PipelineValidationError as ve:
        RUN_STATUS[run_id].update({
            "status": "failed",
            "http_status": 422,
            "error": str(ve),
        })
    except Exception as exc:
        print(f"[ERROR] Run {run_id} failed:\n{traceback.format_exc()}")
        RUN_STATUS[run_id].update({
            "status": "failed",
            "http_status": 500,
            "error": f"Analysis failed: {exc}",
        })


@app.get("/api")
def home():
    return {
        "message": "Structure AI v2.0",
        "status": "running",
        "endpoints": ["/upload", "/status/{run_id}", "/runs/{run_id}/model.json", "/health", "/docs"],
    }


@app.get("/health")
def health():
    return {"status": "ok", "version": "2.0.0"}


@app.get("/materials")
def get_materials_db():
    return {"rates": COST_TABLE, "specs": MATERIAL_SPECS}


@app.get("/status/{run_id}")
def get_run_status(run_id: str):
    entry = RUN_STATUS.get(run_id)
    if not entry:
        raise HTTPException(404, f"Run '{run_id}' not found.")
    return entry


@app.post("/upload")
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    pixel_to_meter: float = Query(DEFAULT_PIXEL_TO_METER, gt=0.0001, le=1.0),
    skip_text_filter: bool = Query(False),
    debug: bool = Query(False),
    auto_scale: bool = Query(False),
    sync: bool = Query(False),
):
    filename = (file.filename or "").lower()
    if not filename.endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(400, "Unsupported file type. Please upload PNG, JPG, BMP, or TIFF.")

    raw_bytes = await file.read()
    img = _decode_and_validate_image(raw_bytes)
    img, resize_scale = resize_image_if_needed(img, max_edge=MAX_IMAGE_EDGE)
    effective_p2m = pixel_to_meter / resize_scale if resize_scale > 0 else pixel_to_meter

    run_id = uuid.uuid4().hex
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    input_path = str(run_dir / "input.png")
    cv2.imwrite(input_path, img)

    if sync:
        try:
            return run_analysis_pipeline(
                image_path=input_path,
                run_id=run_id,
                pixel_to_meter=effective_p2m,
                skip_text_filter=skip_text_filter,
                debug=debug,
                auto_scale=auto_scale,
            )
        except PipelineValidationError as ve:
            raise HTTPException(422, str(ve))
        except Exception as exc:
            print(f"[ERROR] Sync run {run_id} failed:\n{traceback.format_exc()}")
            raise HTTPException(500, f"Analysis failed: {exc}")

    RUN_STATUS[run_id] = {
        "run_id": run_id,
        "status": "running",
        "step_index": 0,
        "stage": "Queued for analysis",
        "progress": 2,
        "completed_steps": [],
        "result": None,
        "error": None,
    }
    background_tasks.add_task(
        _execute_run_background,
        run_id,
        input_path,
        effective_p2m,
        skip_text_filter,
        debug,
        auto_scale,
    )

    return JSONResponse(
        status_code=202,
        content={
            "status": "queued",
            "run_id": run_id,
            "status_url": f"/status/{run_id}",
        },
    )


FRONTEND_DIR = PROJECT_ROOT / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
