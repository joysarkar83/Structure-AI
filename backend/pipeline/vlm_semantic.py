"""
Optional Gemini Vision Semantic & Auto-Scale Extractor.

When GEMINI_API_KEY is configured, extracts:
- Real room names and normalized (0..1) center coordinates
- Total building width/height in meters from dimension text on the plan
  to auto-calibrate pixel_to_meter.
"""

import base64
import json
import os
import re
import urllib.request
from typing import Dict, List, Optional

from config import GEMINI_API_KEY, GEMINI_MODEL


def parse_gemini_semantic_payload(payload: Dict, image_width: int, image_height: int) -> Dict:
    """Convert raw Gemini JSON response into pixel-space room annotations and auto pixel_to_meter."""
    rooms_out: List[Dict] = []
    for r in payload.get("rooms", []) or []:
        name = str(r.get("name", "")).strip()
        if not name:
            continue
        xn = max(0.0, min(1.0, float(r.get("x_norm", 0.5))))
        yn = max(0.0, min(1.0, float(r.get("y_norm", 0.5))))
        rooms_out.append({
            "text": name,
            "center_x": int(round(xn * image_width)),
            "center_y": int(round(yn * image_height)),
        })

    calib = payload.get("calibration") or {}
    auto_p2m: Optional[float] = None
    total_w_m = calib.get("total_width_meters")
    w_ratio = calib.get("building_width_px_ratio")
    if total_w_m and w_ratio and float(total_w_m) > 1.0 and 0.1 < float(w_ratio) <= 1.0:
        candidate = float(total_w_m) / (float(w_ratio) * float(image_width))
        if 0.0005 <= candidate <= 0.5:
            auto_p2m = round(candidate, 6)
    else:
        total_h_m = calib.get("total_height_meters")
        h_ratio = calib.get("building_height_px_ratio")
        if total_h_m and h_ratio and float(total_h_m) > 1.0 and 0.1 < float(h_ratio) <= 1.0:
            candidate = float(total_h_m) / (float(h_ratio) * float(image_height))
            if 0.0005 <= candidate <= 0.5:
                auto_p2m = round(candidate, 6)

    return {
        "room_annotations": rooms_out,
        "auto_pixel_to_meter": auto_p2m,
        "calibration_note": calib.get("note", ""),
    }


def analyze_semantics_with_gemini(
    image_path: str,
    image_width: int,
    image_height: int,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Optional[Dict]:
    """
    Call Gemini Vision REST API to extract room labels and dimension-based scale.
    Returns None if GEMINI_API_KEY is not configured or on API failure.
    """
    key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", GEMINI_API_KEY)).strip()
    if not key:
        return None

    model_name = model or GEMINI_MODEL
    with open(image_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode("ascii")

    ext = os.path.splitext(image_path)[1].lower()
    mime = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"

    prompt = (
        "Analyze this architectural floor plan image. Return ONLY valid JSON with this exact schema:\n"
        "{\n"
        '  "rooms": [{"name": "Room Label", "x_norm": 0.0-1.0, "y_norm": 0.0-1.0}],\n'
        '  "calibration": {\n'
        '    "total_width_meters": number or null,\n'
        '    "building_width_px_ratio": number (0.1-1.0) or null,\n'
        '    "total_height_meters": number or null,\n'
        '    "building_height_px_ratio": number (0.1-1.0) or null,\n'
        '    "note": "brief summary of dimension labels read"\n'
        "  }\n"
        "}\n"
        "Convert feet/inches dimensions (e.g. 15'1\" + 17'1\" + 17'1\" = 49.25 ft = 15.01 m) into meters."
    )

    body = json.dumps({
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": mime, "data": img_b64}},
            ]
        }],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }).encode("utf-8")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = raw["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
        parsed = json.loads(text)
        return parse_gemini_semantic_payload(parsed, image_width, image_height)
    except Exception as exc:
        print(f"[WARNING] Gemini semantic extraction skipped: {exc}")
        return None
