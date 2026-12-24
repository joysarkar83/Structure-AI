"""Central configuration for StructureAI backend."""

import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
RUNS_DIR = BASE_DIR / "runs"
MODELS_DIR = BASE_DIR / "models"
PRICING_CONFIG_PATH = BASE_DIR / "pricing_config.json"


def _load_dotenv(env_path: Path) -> None:
    """Load KEY=VALUE pairs from a .env file into os.environ without overwriting existing vars."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, val)


_load_dotenv(PROJECT_ROOT / ".env")
_load_dotenv(BASE_DIR / ".env")

# Hybrid AI configuration (optional; graceful OpenCV fallback when unset)
PLANFORMER_DIR = Path(os.environ.get("PLANFORMER_DIR", str(MODELS_DIR / "planformer")))
PLANFORMER_REPO = os.environ.get("PLANFORMER_REPO", "marklpd/planformer-rooms-cubicasa5k")
CUBICASA_ONNX_PATH = Path(os.environ.get("CUBICASA_ONNX_PATH", str(MODELS_DIR / "cubicasa5k.onnx")))
CUBICASA_PTH_PATH = Path(os.environ.get("CUBICASA_PTH_PATH", str(PLANFORMER_DIR / "model.safetensors")))
CUBICASA_AUTO_DOWNLOAD = os.environ.get("CUBICASA_AUTO_DOWNLOAD", "").strip().lower() in ("1", "true", "yes")
CUBICASA_MODEL_URL = os.environ.get(
    "CUBICASA_MODEL_URL",
    "https://huggingface.co/marklpd/planformer-rooms-cubicasa5k/resolve/main/model.safetensors",
).strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

# Upload & image constraints
MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_IMAGE_EDGE = 2500                # cap longest edge to prevent slow denoising
ALLOWED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".tiff")

# Explicit CORS origins for frontend dev & local servers
CORS_ORIGINS = [
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:5501",
    "http://localhost:5501",
]


def load_pricing_config() -> dict:
    """Load externalized pricing, geometry, and span thresholds from JSON."""
    defaults = {
        "default_pixel_to_meter": 0.025,
        "wall_height_m": 3.0,
        "contingency_factor": 1.12,
        "gst_rate": 0.18,
        "span_thresholds_m": {"medium": 4.5, "high": 6.0, "critical": 9.0},
        "material_rates_inr": {
            "RCC": {"material": 2800, "labor": 1200, "unit": "sqm"},
            "AAC Block": {"material": 750, "labor": 350, "unit": "sqm"},
            "Fly Ash Brick": {"material": 850, "labor": 400, "unit": "sqm"},
            "Steel Frame": {"material": 3500, "labor": 1800, "unit": "sqm"},
            "Precast Concrete": {"material": 2200, "labor": 800, "unit": "sqm"},
            "Red Brick": {"material": 950, "labor": 450, "unit": "sqm"},
        },
    }
    if PRICING_CONFIG_PATH.is_file():
        with open(PRICING_CONFIG_PATH, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        defaults.update(loaded)
    return defaults


PRICING = load_pricing_config()
DEFAULT_PIXEL_TO_METER = float(PRICING["default_pixel_to_meter"])
WALL_HEIGHT_M = float(PRICING["wall_height_m"])
CONTINGENCY_FACTOR = float(PRICING["contingency_factor"])
GST_RATE = float(PRICING["gst_rate"])
SPAN_THRESHOLDS_M = PRICING["span_thresholds_m"]
COST_TABLE = PRICING["material_rates_inr"]
