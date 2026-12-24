"""
Text Detection, OCR Extraction, and Inpainting for Floor Plans.

Identifies text regions in floor plan images using EasyOCR (when available)
or conservative morphological contour analysis, preserves extracted labels for
room/3D annotations, and inpaints text boxes so wall continuity is preserved.
"""

import cv2
import numpy as np
from typing import Tuple, List, Dict

_OCR_READER = None
_OCR_TRIED = False


def _get_easyocr_reader():
    global _OCR_READER, _OCR_TRIED
    if _OCR_TRIED:
        return _OCR_READER
    _OCR_TRIED = True
    try:
        import easyocr
        _OCR_READER = easyocr.Reader(["en"], gpu=False, verbose=False)
    except Exception:
        _OCR_READER = None
    return _OCR_READER


def detect_text_regions(gray_image: np.ndarray, enhanced_image: np.ndarray) -> Tuple[np.ndarray, List[Dict]]:
    """
    Detect text regions in a floor plan using EasyOCR (if installed) or
    morphological contour analysis as a fallback.

    Returns:
        mask: Binary mask where text regions are white (255)
        regions: List of detected text region bounding boxes (and optional 'text')
    """
    h, w = gray_image.shape[:2]
    text_mask = np.zeros((h, w), dtype=np.uint8)
    text_regions: List[Dict] = []

    reader = _get_easyocr_reader()
    if reader is not None:
        try:
            results = reader.readtext(enhanced_image)
            for bbox, text, conf in results:
                if conf < 0.25 or not text.strip():
                    continue
                xs = [int(pt[0]) for pt in bbox]
                ys = [int(pt[1]) for pt in bbox]
                x1, x2 = max(0, min(xs) - 2), min(w, max(xs) + 2)
                y1, y2 = max(0, min(ys) - 2), min(h, max(ys) + 2)
                tw, th = x2 - x1, y2 - y1
                if tw < 8 or th < 8 or (tw * th) > h * w * 0.08:
                    continue
                cv2.rectangle(text_mask, (x1, y1), (x2, y2), 255, -1)
                text_regions.append({
                    "x": x1, "y": y1, "width": tw, "height": th,
                    "center_x": (x1 + x2) // 2, "center_y": (y1 + y2) // 2,
                    "area": tw * th, "text": text.strip(), "confidence": float(conf),
                })
            if text_regions:
                return text_mask, text_regions
        except Exception:
            pass

    # Fallback: conservative morphological contour analysis
    _, binary = cv2.threshold(enhanced_image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    binary_inv = cv2.bitwise_not(binary)
    kernel_erode = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2, 2))
    eroded = cv2.erode(binary_inv, kernel_erode, iterations=1)
    contours, _ = cv2.findContours(eroded, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 200 or area > h * w * 0.08:
            continue

        x, y, tw, th = cv2.boundingRect(contour)
        min_dim = min(tw, th)
        max_dim = max(tw, th)
        aspect_ratio = max_dim / (min_dim + 1e-6)

        hull = cv2.convexHull(contour)
        hull_area = cv2.contourArea(hull)
        solidity = float(area) / (hull_area + 1e-6)

        is_text_like = (
            0.7 < solidity < 1.0
            and 1.2 < aspect_ratio < 4.0
            and tw >= 15
            and th >= 15
        )
        if is_text_like:
            expand = 3
            x1 = max(0, x - expand)
            y1 = max(0, y - expand)
            x2 = min(w, x + tw + expand)
            y2 = min(h, y + th + expand)
            cv2.rectangle(text_mask, (x1, y1), (x2, y2), 255, -1)
            text_regions.append({
                "x": int(x1), "y": int(y1),
                "width": int(x2 - x1), "height": int(y2 - y1),
                "center_x": int((x1 + x2) // 2), "center_y": int((y1 + y2) // 2),
                "area": int(area),
            })

    return text_mask, text_regions


def inpaint_text_regions(image: np.ndarray, text_mask: np.ndarray) -> np.ndarray:
    """Inpaint detected text regions so wall continuity is preserved."""
    if text_mask is None or cv2.countNonZero(text_mask) == 0:
        return image
    return cv2.inpaint(image, text_mask, inpaintRadius=3, flags=cv2.INPAINT_TELEA)


def create_text_filtered_image(binary_mask: np.ndarray, text_mask: np.ndarray) -> np.ndarray:
    """Remove text regions from a binary wall mask."""
    if text_mask is None or cv2.countNonZero(text_mask) == 0:
        return binary_mask
    return cv2.bitwise_and(binary_mask, cv2.bitwise_not(text_mask))


def extract_text_regions_for_annotation(text_mask: np.ndarray, rooms: List[Dict] = None) -> List[Dict]:
    """Extract text regions as structured annotation metadata."""
    annotations: List[Dict] = []
    if text_mask is None or cv2.countNonZero(text_mask) == 0:
        return annotations

    _, _, stats, centroids = cv2.connectedComponentsWithStats(text_mask, connectivity=8)
    for label_id in range(1, len(stats)):
        x, y, width, height, area = stats[label_id]
        cx, cy = int(centroids[label_id][0]), int(centroids[label_id][1])
        if area < 10:
            continue

        associated_room = None
        if rooms:
            for room_id, room in enumerate(rooms):
                rx, ry = room.get("x", 0), room.get("y", 0)
                rw, rh = room.get("width", 0), room.get("height", 0)
                if rx <= cx <= rx + rw and ry <= cy <= ry + rh:
                    associated_room = room_id
                    break

        annotations.append({
            "type": "text_region",
            "x": int(x), "y": int(y), "width": int(width), "height": int(height),
            "center_x": cx, "center_y": cy, "area": int(area),
            "associated_room": associated_room,
        })
    return annotations


def should_keep_line(line_coords: Tuple[int, int, int, int], text_mask: np.ndarray,
                     min_overlap_ratio: float = 0.3) -> bool:
    """Return True if a detected line is not predominantly inside text_mask."""
    x1, y1, x2, y2 = line_coords
    line_mask = np.zeros_like(text_mask)
    cv2.line(line_mask, (x1, y1), (x2, y2), 255, 2)
    line_pixels = cv2.countNonZero(line_mask)
    if line_pixels == 0:
        return True
    overlap_pixels = cv2.countNonZero(cv2.bitwise_and(line_mask, text_mask))
    return (overlap_pixels / line_pixels) < min_overlap_ratio
