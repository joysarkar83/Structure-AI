"""
Hybrid Floor-Plan Segmentation Stage (PlanFormer CubiCasa5k + ONNX + OpenCV Fallback).

Uses local PlanFormer (marklpd/planformer-rooms-cubicasa5k) when installed to
predict pixel-accurate wall boundaries, doors, windows, and semantic room classes.
Falls back to ONNX or enhanced thick-wall OpenCV segmentation when unavailable.
"""

import importlib.util
import os
import shutil
import sys
import urllib.request
from pathlib import Path
from typing import Dict, Optional
import cv2
import numpy as np

from config import (
    CUBICASA_AUTO_DOWNLOAD,
    CUBICASA_MODEL_URL,
    CUBICASA_ONNX_PATH,
    CUBICASA_PTH_PATH,
    PLANFORMER_DIR,
    PLANFORMER_REPO,
)

_PLANFORMER_MODEL = None
_PLANFORMER_MOD = None
_PLANFORMER_TRIED = False
_ONNX_SESSION = None
_ONNX_TRIED = False


def ensure_cubicasa_weights(
    target_path: Optional[Path] = None,
    url: Optional[str] = None,
    auto_download: Optional[bool] = None,
) -> Optional[Path]:
    """
    Ensure CubiCasa5k weights exist locally. When auto_download is enabled and
    the target file is missing, atomically download it from url.
    """
    dest = Path(target_path or CUBICASA_PTH_PATH)
    if dest.is_file():
        return dest

    enabled = CUBICASA_AUTO_DOWNLOAD if auto_download is None else auto_download
    src_url = (url or CUBICASA_MODEL_URL).strip()
    if not enabled or not src_url:
        return None

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".tmp")
    try:
        print(f"[INFO] Downloading CubiCasa5k weights from {src_url} -> {dest}")
        with urllib.request.urlopen(src_url, timeout=120) as resp, open(tmp_path, "wb") as out:
            shutil.copyfileobj(resp, out)
        os.replace(tmp_path, dest)
        return dest
    except Exception as exc:
        print(f"[WARNING] CubiCasa5k auto-download failed: {exc}")
        if tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        return None


def _load_planformer():
    global _PLANFORMER_MODEL, _PLANFORMER_MOD, _PLANFORMER_TRIED
    if _PLANFORMER_TRIED:
        return _PLANFORMER_MODEL, _PLANFORMER_MOD
    _PLANFORMER_TRIED = True

    if importlib.util.find_spec("torch") is None or importlib.util.find_spec("transformers") is None:
        return None, None

    model_file = Path(PLANFORMER_DIR) / "model.safetensors"
    script_file = Path(PLANFORMER_DIR) / "planformer_rooms.py"
    if not (model_file.is_file() and script_file.is_file()):
        if not CUBICASA_AUTO_DOWNLOAD:
            return None, None
        try:
            from huggingface_hub import hf_hub_download
            Path(PLANFORMER_DIR).mkdir(parents=True, exist_ok=True)
            for fname in ("planformer_rooms.py", "config.json", "model.safetensors"):
                hf_hub_download(repo_id=PLANFORMER_REPO, filename=fname, local_dir=str(PLANFORMER_DIR))
        except Exception as exc:
            print(f"[WARNING] PlanFormer download failed: {exc}")
            return None, None

    try:
        if str(PLANFORMER_DIR) not in sys.path:
            sys.path.insert(0, str(PLANFORMER_DIR))
        import planformer_rooms
        _PLANFORMER_MOD = planformer_rooms
        _PLANFORMER_MODEL = planformer_rooms.load(str(PLANFORMER_DIR))
    except Exception as exc:
        print(f"[WARNING] PlanFormer load failed: {exc}")
        _PLANFORMER_MODEL = None
        _PLANFORMER_MOD = None
    return _PLANFORMER_MODEL, _PLANFORMER_MOD


def _load_onnx_session():
    global _ONNX_SESSION, _ONNX_TRIED
    if _ONNX_TRIED:
        return _ONNX_SESSION
    _ONNX_TRIED = True
    if not Path(CUBICASA_ONNX_PATH).is_file() or importlib.util.find_spec("onnxruntime") is None:
        return None
    try:
        import onnxruntime as ort
        _ONNX_SESSION = ort.InferenceSession(str(CUBICASA_ONNX_PATH), providers=["CPUExecutionProvider"])
    except Exception as exc:
        print(f"[WARNING] CubiCasa5k ONNX load failed: {exc}")
        _ONNX_SESSION = None
    return _ONNX_SESSION


def _run_planformer(image_bgr: np.ndarray) -> Optional[Dict]:
    model, mod = _load_planformer()
    if model is None or mod is None:
        return None

    h, w = image_bgr.shape[:2]
    rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    input_size = int(model.config["settings"].get("ROOM_INPUT", 256))
    frame_size = int(model.config["settings"].get("ROOM_FRAME", 256))
    frame, scale, (left, top) = mod.to_frame(rgb, size=input_size)

    maps = mod.predict_maps(model, frame[None, ...], tta=False)[0]  # (7, F, F)
    f_scale = frame_size / float(input_size)
    crop_x0 = max(0, int(round(left * f_scale)))
    crop_y0 = max(0, int(round(top * f_scale)))
    crop_w = max(1, int(round(w * scale * f_scale)))
    crop_h = max(1, int(round(h * scale * f_scale)))
    crop_x1 = min(frame_size, crop_x0 + crop_w)
    crop_y1 = min(frame_size, crop_y0 + crop_h)

    def _unpad(arr, thresh=None):
        cropped = arr[crop_y0:crop_y1, crop_x0:crop_x1]
        resized = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_NEAREST if thresh is None else cv2.INTER_LINEAR)
        if thresh is None:
            return resized
        return ((resized >= thresh).astype(np.uint8)) * 255

    boundary_t = int(round(model.config.get("decode", {}).get("boundary_t", 0.3) * 255))
    opening_t = int(round(model.config.get("decode", {}).get("opening_t", 0.6) * 255))

    return {
        "semantic_map": _unpad(maps[0], thresh=None),
        "wall_mask": _unpad(maps[1], thresh=boundary_t),
        "window_mask": _unpad(maps[2], thresh=opening_t),
        "door_mask": _unpad(maps[3], thresh=opening_t),
        "room_categories": model.config["settings"].get("ROOM_CATEGORIES", []),
        "source": "planformer_cubicasa5k",
    }


def _opencv_thick_wall_segmentation(image_bgr: np.ndarray) -> Dict[str, np.ndarray]:
    """
    Enhanced OpenCV fallback:
    - Isolates thick structural walls (removing 1-2px furniture & dimension rulers)
    - Bridges window gaps along wall axes so perimeter walls remain continuous
    """
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    k_thick = max(3, min(7, int(round(min(h, w) * 0.007))))
    thick_mask = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((k_thick, k_thick), np.uint8))

    thick_ratio = cv2.countNonZero(thick_mask) / float(h * w)
    if thick_ratio >= 0.01:
        bridge_k = max(27, int(min(h, w) * 0.095) | 1)
        band_w = max(2, k_thick - 1)
        closed_h = cv2.morphologyEx(thick_mask, cv2.MORPH_CLOSE, np.ones((band_w, bridge_k), np.uint8))
        closed_v = cv2.morphologyEx(thick_mask, cv2.MORPH_CLOSE, np.ones((bridge_k, band_w), np.uint8))

        k_len = max(16, int(min(h, w) * 0.035))
        h_walls = cv2.morphologyEx(closed_h, cv2.MORPH_OPEN, np.ones((band_w, k_len), np.uint8))
        v_walls = cv2.morphologyEx(closed_v, cv2.MORPH_OPEN, np.ones((k_len, band_w), np.uint8))
        wall_mask = cv2.bitwise_or(h_walls, v_walls)
    else:
        wall_mask = np.zeros((h, w), dtype=np.uint8)

    empty = np.zeros((h, w), dtype=np.uint8)
    return {
        "wall_mask": wall_mask,
        "door_mask": empty,
        "window_mask": empty.copy(),
    }


def segment_floor_plan(image_bgr: np.ndarray) -> Dict:
    """
    Run local PlanFormer (CubiCasa5k) segmentation when available, otherwise
    use the enhanced OpenCV thick-wall segmentation fallback.
    """
    pf_res = _run_planformer(image_bgr)
    if pf_res is not None:
        return pf_res

    masks = _opencv_thick_wall_segmentation(image_bgr)
    masks["source"] = "opencv_fallback"
    return masks
