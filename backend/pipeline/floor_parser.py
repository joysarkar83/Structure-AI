import os
import cv2
import numpy as np
from .text_filter import (
    detect_text_regions,
    create_text_filtered_image,
    inpaint_text_regions,
)


def parse_floor_plan(image_path, debug=False, skip_text_filter=False):
    """
    Enhanced floor plan parsing with optional OCR/contour text filtering and inpainting:
    - CLAHE + denoising
    - Detect text regions and inpaint them so wall continuity is preserved
    - Adaptive + Otsu thresholding
    - Morphological cleanup & directional strengthening
    - Scale-adaptive Probabilistic Hough line extraction
    """
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Cannot read image: {image_path}")

    h, w = img.shape[:2]
    debug_dir = None
    if debug:
        debug_dir = os.path.join(os.path.dirname(image_path), "debug_output")
        os.makedirs(debug_dir, exist_ok=True)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    denoised = cv2.fastNlMeansDenoising(gray, h=10)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)

    if debug_dir:
        cv2.imwrite(os.path.join(debug_dir, "01_enhanced.png"), enhanced)

    text_mask = np.zeros((h, w), dtype=np.uint8)
    text_regions = []
    if not skip_text_filter:
        try:
            text_mask, text_regions = detect_text_regions(gray, enhanced)
            enhanced = inpaint_text_regions(enhanced, text_mask)
        except Exception as e:
            print(f"[WARNING] Text filtering failed: {e}. Continuing without text filtering.")
            text_mask = np.zeros((h, w), dtype=np.uint8)
            text_regions = []

    if debug_dir:
        cv2.imwrite(os.path.join(debug_dir, "02_text_mask.png"), text_mask)

    adaptive = cv2.adaptiveThreshold(
        enhanced, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        blockSize=15,
        C=4,
    )
    _, otsu = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    combined = cv2.bitwise_or(adaptive, otsu)

    if not skip_text_filter and cv2.countNonZero(text_mask) > 0:
        combined = create_text_filtered_image(combined, text_mask)

    kernel_clean = np.ones((2, 2), np.uint8)
    cleaned = cv2.morphologyEx(combined, cv2.MORPH_OPEN, kernel_clean, iterations=1)
    kernel_dilate = np.ones((2, 2), np.uint8)
    strengthened = cv2.dilate(cleaned, kernel_dilate, iterations=1)

    if debug_dir:
        cv2.imwrite(os.path.join(debug_dir, "06_strengthened.png"), strengthened)

    scale = max(w, h) / 800.0
    min_line_len = max(20, int(60 * scale))
    max_gap = max(8, int(20 * scale))
    threshold = max(30, int(80 * scale))

    lines = cv2.HoughLinesP(
        strengthened,
        rho=1,
        theta=np.pi / 180,
        threshold=threshold,
        minLineLength=min_line_len,
        maxLineGap=max_gap,
    )

    return img, lines, gray, text_mask, text_regions
