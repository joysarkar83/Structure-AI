from config import DEFAULT_PIXEL_TO_METER, SPAN_THRESHOLDS_M


def detect_large_spans(rooms, pixel_to_meter=DEFAULT_PIXEL_TO_METER):
    """Detect rooms with structurally significant spans using calibrated scale."""
    med = SPAN_THRESHOLDS_M["medium"]
    high = SPAN_THRESHOLDS_M["high"]
    crit = SPAN_THRESHOLDS_M["critical"]

    results = []
    for room in rooms:
        w_m = room["width"] * pixel_to_meter
        h_m = room["height"] * pixel_to_meter
        max_span = max(w_m, h_m)
        results.append({
            "room": room.get("label", "Room"),
            "span_width_m": round(w_m, 2),
            "span_height_m": round(h_m, 2),
            "max_span_m": round(max_span, 2),
            "requires_beam": max_span > med,
            "severity": (
                "critical" if max_span > crit else
                "high" if max_span > high else
                "medium" if max_span > med else
                "ok"
            ),
        })
    results.sort(key=lambda r: r["max_span_m"], reverse=True)
    return results
