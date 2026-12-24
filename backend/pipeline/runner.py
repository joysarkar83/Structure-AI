"""Reusable headless pipeline runner for FastAPI and automated tests."""

import cv2
import numpy as np
from pathlib import Path
from typing import Callable, Optional

from config import DEFAULT_PIXEL_TO_METER, MAX_IMAGE_EDGE, RUNS_DIR
from pipeline.ai_segmentation import segment_floor_plan
from pipeline.vlm_semantic import analyze_semantics_with_gemini
from pipeline.floor_parser import parse_floor_plan
from pipeline.wall_detector import detect_walls
from pipeline.room_detector import detect_rooms
from pipeline.door_window_detector import detect_doors_windows
from pipeline.wall_graph import build_wall_graph
from pipeline.boundary import detect_outer_walls
from pipeline.load_bearing import detect_load_bearing
from pipeline.warnings import structural_warnings
from pipeline.span_detector import detect_large_spans
from pipeline.recommender import recommend_materials
from pipeline.cost_estimator import estimate_cost
from pipeline.report_generator import generate_report
from pipeline.model_3d import generate_3d
from pipeline.export_threejs import export_threejs
from diagnostics.intermediate_artifacts import save_intermediate_artifacts


class PipelineValidationError(Exception):
    """Raised when CV fails to detect minimum structural geometry (HTTP 422)."""


def resize_image_if_needed(img: np.ndarray, max_edge: int = MAX_IMAGE_EDGE):
    """Downscale excessively large images so denoising/Hough stay responsive."""
    h, w = img.shape[:2]
    longest = max(h, w)
    if longest <= max_edge:
        return img, 1.0
    scale = max_edge / float(longest)
    new_w, new_h = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return resized, scale


def run_analysis_pipeline(
    image_path: str,
    run_id: str,
    pixel_to_meter: float = DEFAULT_PIXEL_TO_METER,
    skip_text_filter: bool = False,
    debug: bool = False,
    auto_scale: bool = False,
    progress_cb: Optional[Callable[[int, str, int], None]] = None,
) -> dict:
    """
    Execute all 9 structural analysis stages and export isolated run artifacts.
    `progress_cb(step_index, label, pct)` is invoked at each stage.
    """
    def _emit(step_idx: int, label: str, pct: int):
        if progress_cb:
            progress_cb(step_idx, label, pct)

    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    model_path = run_dir / "model.json"

    _emit(0, "AI Segmentation & Image Parsing", 10)
    img, lines, gray, text_mask, text_regions = parse_floor_plan(
        image_path, debug=debug, skip_text_filter=skip_text_filter
    )
    h_img, w_img = img.shape[:2]
    seg = segment_floor_plan(img)
    vlm_meta = analyze_semantics_with_gemini(image_path, w_img, h_img)

    if vlm_meta:
        text_regions = (vlm_meta.get("room_annotations") or []) + (text_regions or [])
        if auto_scale and vlm_meta.get("auto_pixel_to_meter"):
            pixel_to_meter = vlm_meta["auto_pixel_to_meter"]

    _emit(1, "Wall Detection & Skeletonization", 22)
    walls = detect_walls(lines, image_gray=gray, wall_mask=seg.get("wall_mask"))
    if not walls:
        raise PipelineValidationError(
            "No walls detected — try a higher-contrast image or enable Skip Text Filter."
        )

    _emit(2, "Room Detection & Labeling", 34)
    wall_graph = build_wall_graph(walls)
    if len(walls) >= 6:
        degrees = wall_graph.get("degrees", {})
        filtered = [
            w for w in walls
            if w.get("length", 0) >= 48
            or degrees.get(tuple(w["start"]), 0) > 1
            or degrees.get(tuple(w["end"]), 0) > 1
        ]
        if len(filtered) >= 4:
            walls = filtered
            wall_graph = build_wall_graph(walls)
    rooms = detect_rooms(
        img,
        pixel_to_meter=pixel_to_meter,
        text_regions=text_regions,
        walls=walls,
        semantic_map=seg.get("semantic_map"),
        room_categories=seg.get("room_categories"),
    )
    if not rooms:
        raise PipelineValidationError(
            "No enclosed rooms detected — ensure exterior/interior walls form closed boundaries."
        )

    _emit(3, "Door & Window Detection", 46)
    doors, windows = detect_doors_windows(
        img,
        walls=walls,
        door_mask=seg.get("door_mask"),
        window_mask=seg.get("window_mask"),
    )

    _emit(4, "Load-Bearing Classification", 58)
    outer_walls, _ = detect_outer_walls(walls)
    load_bearing, partitions = detect_load_bearing(walls, wall_graph, outer_walls)
    lb_ids = {id(w) for w in load_bearing}
    for w in walls:
        w["type"] = "load_bearing" if id(w) in lb_ids else "partition"

    _emit(5, "Structural Warnings & Span Analysis", 70)
    warnings = structural_warnings(walls, rooms, pixel_to_meter=pixel_to_meter)
    span_analysis = detect_large_spans(rooms, pixel_to_meter=pixel_to_meter)

    _emit(6, "Material Recommendations", 80)
    recommendations = recommend_materials(load_bearing, partitions)

    _emit(7, "Cost Estimation & Report", 90)
    cost_estimation = estimate_cost(walls, recommendations, pixel_to_meter=pixel_to_meter)
    report = generate_report(
        walls, rooms, load_bearing, recommendations, cost_estimation, warnings,
        pixel_to_meter=pixel_to_meter,
    )

    _emit(8, "3D Model Generation & Export", 96)
    model = generate_3d(
        walls, rooms, doors, windows, warnings,
        text_regions=text_regions, pixel_to_meter=pixel_to_meter,
    )
    export_threejs(model, output_path=model_path)

    artifact_dir = save_intermediate_artifacts(
        base_dir=str(run_dir),
        original_image=img,
        gray=gray,
        lines_raw=lines,
        walls=walls,
        rooms=rooms,
        doors=doors,
        windows=windows,
        wall_graph=wall_graph,
        load_bearing=load_bearing,
        partitions=partitions,
        recommendations=recommendations,
        cost_estimation=cost_estimation,
        span_analysis=span_analysis,
        warnings=warnings,
        model=model,
    )

    _emit(9, "Analysis Complete", 100)

    return {
        "status": "success",
        "run_id": run_id,
        "model_url": f"/runs/{run_id}/model.json",
        "pixel_to_meter": pixel_to_meter,
        "ai_metadata": {
            "segmentation_source": seg.get("source", "opencv_fallback"),
            "vlm_used": vlm_meta is not None,
            "auto_calibrated_p2m": vlm_meta.get("auto_pixel_to_meter") if vlm_meta else None,
            "calibration_note": vlm_meta.get("calibration_note", "") if vlm_meta else "",
        },
        "summary": {
            "walls_detected": len(walls),
            "rooms_detected": len(rooms),
            "doors_detected": len(doors),
            "windows_detected": len(windows),
            "load_bearing_walls": len(load_bearing),
            "partition_walls": len(partitions),
        },
        "structural_grade": report["structural_grade"],
        "building_stats": model.get("stats", {}),
        "material_recommendations": recommendations,
        "cost_estimation": cost_estimation,
        "structural_warnings": warnings,
        "span_analysis": span_analysis,
        "rooms": rooms,
        "graph_nodes": len(wall_graph["nodes"]),
        "graph_connections": len(wall_graph["graph"]),
        "report": report,
        "intermediate_output_dir": artifact_dir,
    }
