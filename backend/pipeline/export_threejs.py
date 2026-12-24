import json
import os
from pathlib import Path
from config import PROJECT_ROOT


def export_threejs(data, output_path=None):
    """Write Three.js scene JSON to per-run path or fallback frontend/model.json."""
    if output_path is None:
        target = PROJECT_ROOT / "frontend" / "model.json"
    else:
        target = Path(output_path)

    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    return str(target)
