import math
import cv2
import numpy as np
from collections import defaultdict


def _morphological_thinning(binary_img):
    """Thin binary wall mask to 1px centerlines using ximgproc or morphological skeleton."""
    if hasattr(cv2, "ximgproc") and hasattr(cv2.ximgproc, "thinning"):
        return cv2.ximgproc.thinning(binary_img)

    img = binary_img.copy()
    skel = np.zeros(img.shape, np.uint8)
    element = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    for _ in range(64):
        eroded = cv2.erode(img, element)
        temp = cv2.dilate(eroded, element)
        temp = cv2.subtract(img, temp)
        skel = cv2.bitwise_or(skel, temp)
        img = eroded
        if cv2.countNonZero(img) == 0:
            break
    return skel


def extract_directional_wall_lines(image_gray):
    """
    Isolate solid thick walls (filtering out 1-2px furniture, dimension rulers, and text),
    then extract directional centerlines via thinning.
    Returns (lines_list, used_thick_mask).
    """
    if image_gray is None:
        return [], False

    h, w = image_gray.shape[:2]
    _, binary = cv2.threshold(image_gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # 1. Remove 1-2px thin lines (furniture, dimension rulers, door arcs, text)
    k_thick = max(3, min(7, int(round(min(h, w) * 0.007))))
    thick_kernel = np.ones((k_thick, k_thick), np.uint8)
    thick_mask = cv2.morphologyEx(binary, cv2.MORPH_OPEN, thick_kernel)

    thick_ratio = cv2.countNonZero(thick_mask) / float(h * w)
    if thick_ratio < 0.01:
        # Thin-line / hollow-wall CAD drawing fallback
        return [], False

    # 2. Directional morphological opening to keep only structural wall runs
    k_len = max(16, int(min(h, w) * 0.035))
    k_w = max(2, k_thick - 1)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_len, k_w))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k_w, k_len))

    h_walls = cv2.morphologyEx(thick_mask, cv2.MORPH_OPEN, h_kernel)
    v_walls = cv2.morphologyEx(thick_mask, cv2.MORPH_OPEN, v_kernel)
    wall_mask = cv2.bitwise_or(h_walls, v_walls)

    # 3. Thin to 1px centerlines so each thick wall becomes one clean line
    skel = _morphological_thinning(wall_mask)
    min_len = max(20, int(min(h, w) * 0.04))
    lines = cv2.HoughLinesP(skel, rho=1, theta=np.pi / 180, threshold=15, minLineLength=min_len, maxLineGap=18)
    if lines is None:
        return [], True
    return [tuple(map(int, row)) for row in np.reshape(lines, (-1, 4))], True

def remove_duplicate_walls(walls, threshold=20):

    unique = []

    for w in walls:

        duplicate = False

        for u in unique:

            if (
                abs(w["start"][0] - u["start"][0]) < threshold and
                abs(w["start"][1] - u["start"][1]) < threshold and
                abs(w["end"][0] - u["end"][0]) < threshold and
                abs(w["end"][1] - u["end"][1]) < threshold
            ):
                duplicate = True
                break

        if not duplicate:
            unique.append(w)

    return unique

def line_length(x1, y1, x2, y2):
    return math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)


def snap_line(x1, y1, x2, y2):
    """Snap near-axis lines to perfectly horizontal or vertical."""
    dx = abs(x2 - x1)
    dy = abs(y2 - y1)
    if dx > dy:
        avg_y = (y1 + y2) // 2
        return int(x1), int(avg_y), int(x2), int(avg_y)
    else:
        avg_x = (x1 + x2) // 2
        return int(avg_x), int(y1), int(avg_x), int(y2)


def line_angle(x1, y1, x2, y2):
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180


def cluster_lines(lines, angle_threshold=15):
    horizontal, vertical, diagonal = [], [], []
    for x1, y1, x2, y2 in lines:
        angle = line_angle(x1, y1, x2, y2)
        if angle < angle_threshold or angle > 180 - angle_threshold:
            horizontal.append((x1, y1, x2, y2))
        elif 90 - angle_threshold < angle < 90 + angle_threshold:
            vertical.append((x1, y1, x2, y2))
        else:
            diagonal.append((x1, y1, x2, y2))
    return horizontal, vertical, diagonal


def merge_collinear(lines, axis, band=18, gap=30):
    if not lines:
        return []
    bands = defaultdict(list)
    for x1, y1, x2, y2 in lines:
        coord = ((y1 + y2) / 2) if axis == 'h' else ((x1 + x2) / 2)
        key = round(coord / band) * band
        bands[key].append((x1, y1, x2, y2))

    merged = []
    for key, grp in bands.items():
        if axis == 'h':
            avg_y = int(np.mean([(l[1] + l[3]) / 2 for l in grp]))
            segs = sorted([(min(l[0], l[2]), max(l[0], l[2])) for l in grp])
            result = [list(segs[0])]
            for s, e in segs[1:]:
                if s <= result[-1][1] + gap:
                    result[-1][1] = max(result[-1][1], e)
                else:
                    result.append([s, e])
            for s, e in result:
                merged.append((int(s), int(avg_y), int(e), int(avg_y)))
        else:
            avg_x = int(np.mean([(l[0] + l[2]) / 2 for l in grp]))
            segs = sorted([(min(l[1], l[3]), max(l[1], l[3])) for l in grp])
            result = [list(segs[0])]
            for s, e in segs[1:]:
                if s <= result[-1][1] + gap:
                    result[-1][1] = max(result[-1][1], e)
                else:
                    result.append([s, e])
            for s, e in result:
                merged.append((int(avg_x), int(s), int(avg_x), int(e)))
    return merged


def deduplicate(walls, tol=20):
    unique = []
    for w in walls:
        dup = False
        for u in unique:
            d1 = abs(w[0]-u[0]) + abs(w[1]-u[1]) + abs(w[2]-u[2]) + abs(w[3]-u[3])
            d2 = abs(w[0]-u[2]) + abs(w[1]-u[3]) + abs(w[2]-u[0]) + abs(w[3]-u[1])
            if d1 < tol * 4 or d2 < tol * 4:
                dup = True
                break
        if not dup:
            unique.append(w)
    return unique


def _extract_lines_from_wall_mask(wall_mask):
    """Thin a binary wall mask (from CubiCasa5k or OpenCV) and extract line segments."""
    h, w = wall_mask.shape[:2]
    skel = _morphological_thinning(wall_mask)
    min_len = max(18, int(min(h, w) * 0.035))
    lines = cv2.HoughLinesP(skel, rho=1, theta=np.pi / 180, threshold=15, minLineLength=min_len, maxLineGap=18)
    if lines is None:
        return []
    return [tuple(map(int, row)) for row in np.reshape(lines, (-1, 4))]


def detect_walls(lines, image_gray=None, wall_mask=None):
    """
    Enhanced wall detection:
    - Prefer AI/segmented binary wall_mask when provided (CubiCasa5k or thick-wall fallback)
    - Fall back to directional thick-wall extraction or HoughLinesP
    - Snap to H/V, cluster, merge collinear segments, and deduplicate
    """
    raw = []
    used_mask = False
    min_seg = 40

    if wall_mask is not None and cv2.countNonZero(wall_mask) > 0:
        h, w = wall_mask.shape[:2]
        min_seg = max(24, int(min(h, w) * 0.045))
        for x1, y1, x2, y2 in _extract_lines_from_wall_mask(wall_mask):
            if line_length(x1, y1, x2, y2) > min_seg * 0.7:
                raw.append(snap_line(x1, y1, x2, y2))
        used_mask = len(raw) > 0

    if not used_mask and image_gray is not None:
        h, w = image_gray.shape[:2]
        min_seg = max(24, int(min(h, w) * 0.045))
        dir_lines, used_mask = extract_directional_wall_lines(image_gray)
        for x1, y1, x2, y2 in dir_lines:
            if line_length(x1, y1, x2, y2) > min_seg * 0.7:
                raw.append(snap_line(x1, y1, x2, y2))

    if not used_mask and lines is not None:
        for x1, y1, x2, y2 in np.reshape(lines, (-1, 4)):
            if line_length(x1, y1, x2, y2) > min_seg:
                raw.append(snap_line(x1, y1, x2, y2))

    if not raw:
        return []

    horizontal, vertical, diagonal = cluster_lines(raw)
    merged_h = merge_collinear(horizontal, 'h', band=20, gap=32)
    merged_v = merge_collinear(vertical, 'v', band=20, gap=32)

    all_lines = merged_h + merged_v + diagonal
    all_lines = [l for l in all_lines if line_length(*l) >= min_seg]
    all_lines = deduplicate(all_lines)

    walls = []
    for x1, y1, x2, y2 in all_lines:
        length = line_length(x1, y1, x2, y2)
        is_h = abs(x2 - x1) >= abs(y2 - y1)
        walls.append({
            "start": (int(x1), int(y1)),
            "end": (int(x2), int(y2)),
            "length": float(length),
            "orientation": "horizontal" if is_h else "vertical",
            "thickness": 12
        })

    walls = remove_duplicate_walls(walls)
    walls.sort(key=lambda w: w["length"], reverse=True)
    return walls
