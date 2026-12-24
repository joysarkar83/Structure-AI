import cv2
import numpy as np
from config import DEFAULT_PIXEL_TO_METER


def _detect_rooms_from_semantic_map(semantic_map, room_categories, pixel_to_meter, text_regions=None):
    """Extract individual room regions and architectural labels from PlanFormer semantic_map."""
    h_img, w_img = semantic_map.shape[:2]
    min_area = max(900, int(h_img * w_img * 0.004))
    max_area = int(h_img * w_img * 0.5)
    rooms = []
    counts = {}

    for cls_id in range(1, len(room_categories) + 1):
        cat_name = room_categories[cls_id - 1]
        if cat_name in ("Undefined",):
            continue
        cls_mask = (semantic_map == cls_id).astype(np.uint8) * 255
        if cv2.countNonZero(cls_mask) < min_area:
            continue
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(cls_mask, connectivity=8)
        for i in range(1, num_labels):
            x, y, w, h, area = stats[i]
            if not (min_area < area < max_area):
                continue
            counts[cat_name] = counts.get(cat_name, 0) + 1
            label = f"{cat_name} {counts[cat_name]}" if counts[cat_name] > 1 else cat_name
            if text_regions:
                for tr in text_regions:
                    txt = tr.get("text")
                    cx, cy = tr.get("center_x", -1), tr.get("center_y", -1)
                    if txt and x <= cx <= x + w and y <= cy <= y + h:
                        label = txt
                        break
            rooms.append({
                "label": label,
                "x": int(x),
                "y": int(y),
                "width": int(w),
                "height": int(h),
                "area": int(area),
                "area_sqm": round(area * pixel_to_meter * pixel_to_meter, 2),
                "aspect_ratio": round((w / h) if h != 0 else 1.0, 2),
            })
    return rooms


def detect_rooms(image, pixel_to_meter=DEFAULT_PIXEL_TO_METER, text_regions=None, walls=None, semantic_map=None, room_categories=None):
    """
    Detect rooms using PlanFormer semantic_map when available, otherwise connected
    components on isolated structural walls.
    """
    if semantic_map is not None and room_categories:
        ai_rooms = _detect_rooms_from_semantic_map(semantic_map, room_categories, pixel_to_meter, text_regions=text_regions)
        if ai_rooms:
            return ai_rooms
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h_img, w_img = gray.shape[:2]

    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    k_thick = max(3, min(7, int(round(min(h_img, w_img) * 0.007))))
    thick_walls = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((k_thick, k_thick), np.uint8))

    if cv2.countNonZero(thick_walls) / float(h_img * w_img) >= 0.01:
        mask = thick_walls.copy()
        if walls:
            for wall in walls:
                cv2.line(mask, tuple(wall["start"]), tuple(wall["end"]), 255, 4)
        gap_k = max(25, int(min(h_img, w_img) * 0.08) | 1)
        close_h = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, gap_k), np.uint8))
        close_v = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((gap_k, 3), np.uint8))
        wall_mask = cv2.bitwise_or(close_h, close_v)
    else:
        _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
        wall_mask = cv2.dilate(thresh, np.ones((7, 7), np.uint8), iterations=2)

    free_space = cv2.bitwise_not(wall_mask)
    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(free_space, connectivity=8)

    rooms = []
    min_area = max(1500, int(h_img * w_img * 0.008))
    max_area = int(h_img * w_img * 0.5)

    for i in range(1, num_labels):
        x = stats[i, cv2.CC_STAT_LEFT]
        y = stats[i, cv2.CC_STAT_TOP]
        w = stats[i, cv2.CC_STAT_WIDTH]
        h = stats[i, cv2.CC_STAT_HEIGHT]
        area = stats[i, cv2.CC_STAT_AREA]

        # Skip exterior background touching image edges
        touches_border = (x <= 1 or y <= 1 or (x + w) >= w_img - 1 or (y + h) >= h_img - 1)
        if touches_border and area > h_img * w_img * 0.15:
            continue

        if min_area < area < max_area:
            label = f"Room {len(rooms) + 1}"
            if text_regions:
                for tr in text_regions:
                    txt = tr.get("text")
                    cx, cy = tr.get("center_x", -1), tr.get("center_y", -1)
                    if txt and x <= cx <= x + w and y <= cy <= y + h:
                        label = txt
                        break

            rooms.append({
                "label": label,
                "x": int(x),
                "y": int(y),
                "width": int(w),
                "height": int(h),
                "area": int(area),
                "area_sqm": round(area * pixel_to_meter * pixel_to_meter, 2),
                "aspect_ratio": round((w / h) if h != 0 else 1.0, 2),
            })

    return rooms
