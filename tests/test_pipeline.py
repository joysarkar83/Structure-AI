"""Smoke tests for StructureAI v2.0 backend pipeline."""

import json
import os
import sys
import uuid
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def test_pricing_config_loaded():
    from config import COST_TABLE, GST_RATE, SPAN_THRESHOLDS_M, WALL_HEIGHT_M

    assert WALL_HEIGHT_M == 3.0
    assert GST_RATE == 0.18
    assert "RCC" in COST_TABLE
    assert SPAN_THRESHOLDS_M["critical"] == 9.0


def test_pipeline_smoke_on_sample():
    cv2 = pytest.importorskip("cv2")
    from config import RUNS_DIR
    from pipeline.runner import run_analysis_pipeline

    sample_candidates = [
        PROJECT_ROOT / "sample_input" / "sample4.png",
        PROJECT_ROOT / "sample_input" / "sample1.jpg",
    ]
    sample_path = next((p for p in sample_candidates if p.is_file()), None)
    assert sample_path is not None, "No sample floor plan image found in sample_input/"

    run_id = f"test_{uuid.uuid4().hex[:8]}"
    result = run_analysis_pipeline(
        image_path=str(sample_path),
        run_id=run_id,
        pixel_to_meter=0.025,
    )

    assert result["status"] == "success"
    assert result["summary"]["walls_detected"] > 0
    assert result["summary"]["rooms_detected"] > 0
    assert result["cost_estimation"]["total_cost"] > 0

    model_file = RUNS_DIR / run_id / "model.json"
    assert model_file.is_file()
    model_data = json.loads(model_file.read_text(encoding="utf-8"))
    for key in ("walls", "floors", "doors", "windows", "warning_overlays"):
        assert key in model_data


def test_pipeline_rejects_blank_image(tmp_path):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from pipeline.runner import PipelineValidationError, run_analysis_pipeline

    blank_path = tmp_path / "blank.png"
    blank = np.full((600, 600, 3), 255, dtype=np.uint8)
    cv2.imwrite(str(blank_path), blank)

    with pytest.raises(PipelineValidationError):
        run_analysis_pipeline(
            image_path=str(blank_path),
            run_id=f"test_blank_{uuid.uuid4().hex[:6]}",
        )


def test_ai_segmentation_fallback_shapes():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from pipeline.ai_segmentation import _opencv_thick_wall_segmentation, segment_floor_plan

    img = np.full((300, 400, 3), 255, dtype=np.uint8)
    # Draw thick 4-wall perimeter with a 25px window gap on the top wall
    cv2.rectangle(img, (40, 40), (360, 48), (0, 0, 0), -1)
    cv2.rectangle(img, (40, 252), (360, 260), (0, 0, 0), -1)
    cv2.rectangle(img, (40, 40), (48, 260), (0, 0, 0), -1)
    cv2.rectangle(img, (352, 40), (360, 260), (0, 0, 0), -1)
    cv2.rectangle(img, (180, 40), (205, 48), (255, 255, 255), -1)  # 25px window gap

    fb = _opencv_thick_wall_segmentation(img)
    assert fb["wall_mask"][44, 192] > 0

    res = segment_floor_plan(img)
    assert res["wall_mask"].shape == (300, 400)
    assert res["door_mask"].shape == (300, 400)
    assert res["window_mask"].shape == (300, 400)
    assert res["source"] in ("planformer_cubicasa5k", "opencv_fallback", "cubicasa5k_onnx", "cubicasa5k_torch")


def test_vlm_semantic_payload_parsing():
    from pipeline.vlm_semantic import parse_gemini_semantic_payload

    payload = {
        "rooms": [
            {"name": "Kitchen", "x_norm": 0.8, "y_norm": 0.35},
            {"name": "Sitting Room", "x_norm": 0.45, "y_norm": 0.8},
        ],
        "calibration": {
            "total_width_meters": 15.0,
            "building_width_px_ratio": 0.8,
            "note": "49.2 ft total width",
        },
    }
    parsed = parse_gemini_semantic_payload(payload, image_width=1000, image_height=800)
    assert len(parsed["room_annotations"]) == 2
    assert parsed["room_annotations"][0]["text"] == "Kitchen"
    assert parsed["room_annotations"][0]["center_x"] == 800
    assert parsed["auto_pixel_to_meter"] == pytest.approx(15.0 / 800.0, rel=1e-4)


def test_dotenv_loader_and_auto_download(tmp_path, monkeypatch):
    import io
    import urllib.request
    from config import _load_dotenv
    from pipeline.ai_segmentation import ensure_cubicasa_weights

    env_file = tmp_path / ".env"
    env_file.write_text('TEST_HYBRID_KEY="abc123"\n# comment\nEMPTY_KEY=\n', encoding="utf-8")
    monkeypatch.delenv("TEST_HYBRID_KEY", raising=False)
    _load_dotenv(env_file)
    assert os.environ.get("TEST_HYBRID_KEY") == "abc123"

    # Auto-download disabled returns None when file is missing
    target = tmp_path / "models" / "weights.pkl"
    assert ensure_cubicasa_weights(target_path=target, auto_download=False) is None

    # Auto-download enabled atomically writes downloaded bytes
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=120: io.BytesIO(b"mock-weights"))
    downloaded = ensure_cubicasa_weights(
        target_path=target,
        url="https://example.invalid/weights.pkl",
        auto_download=True,
    )
    assert downloaded == target
    assert target.read_bytes() == b"mock-weights"
