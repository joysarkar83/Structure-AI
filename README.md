---
title: Autonomous Structural AI
emoji: 🏗️
colorFrom: yellow
colorTo: red
sdk: docker
app_port: 7860
pinned: false
---

# Autonomous Structural AI (StructureAI v2.0)

Autonomous Structural AI is an end-to-end floor-plan intelligence system that transforms a 2D architectural image into structural diagnostics, a 3D building model, and an engineering specification sheet.

It combines a **Hybrid AI + OpenCV pipeline** (optional CubiCasa5k segmentation + optional Gemini Vision semantic/scale extraction, with an enhanced thick-wall OpenCV fallback), structural heuristics, INR cost estimation, and an Engineering Blueprint frontend.

## Key Capabilities

- **Hybrid Floor-Plan Parsing**:
  - **CubiCasa5k Segmentation** (optional ONNX/PyTorch) for pixel-accurate walls, doors, and windows
  - **Enhanced OpenCV Fallback** with thickness-based wall isolation (strips thin furniture & dimension lines) and directional window-gap bridging
  - **Gemini Vision** (optional via `GEMINI_API_KEY`) or **EasyOCR** / contour filtering + `cv2.inpaint` for room labeling and automatic `pixel_to_meter` calibration
- **Scale Calibration**:
  - UI presets (`Default 0.025 m/px`, `72/150/300 DPI`) or interactive **2-Point Calibration** directly on the uploaded floor plan
- **Structural Analysis & Costing**:
  - Classifies walls into load-bearing vs. partition candidates via boundary & connectivity graph analysis
  - Evaluates room spans (`4.5 m`, `6.0 m`, `9.0 m` thresholds), structural warnings, and overall safety grade (`A+`–`F`)
  - Estimates material + labor + `12%` contingency + `18%` GST from externalized INR rates in `backend/pricing_config.json`
- **Isolated Per-Run 3D Export**:
  - Generates isolated per-run artifacts in `backend/runs/{run_id}/model.json` and streams real stage progress via `GET /status/{run_id}`

## Tech Stack

- **Backend**: FastAPI, Uvicorn, OpenCV, NumPy, Pillow
- **Frontend**: HTML/CSS/JavaScript (Engineering Blueprint Design System) + Three.js (`r128`)
- **Testing**: `pytest`

## Repository Structure

```text
Autonomous-Structural-AI/
├── backend/
│   ├── app.py                     # FastAPI routes, CORS, upload validation, /status/{run_id}
│   ├── config.py                  # Paths, upload limits, CORS, pricing/threshold loader
│   ├── pricing_config.json        # Externalized INR rates, GST, contingency, span thresholds
│   ├── diagnostics/
│   │   └── intermediate_artifacts.py
│   ├── pipeline/
│   │   ├── ai_segmentation.py     # CubiCasa5k (ONNX/PyTorch) + OpenCV thick-wall fallback
│   │   ├── vlm_semantic.py        # Optional Gemini Vision room labeling & auto-scale
│   │   ├── floor_parser.py        # CLAHE + text inpainting + Hough preprocessing
│   │   ├── text_filter.py         # EasyOCR / contour text detection & inpainting
│   │   ├── wall_detector.py       # Wall skeletonization, collinear merge, deduplication
│   │   ├── wall_graph.py          # Endpoint connectivity graph & node degrees
│   │   ├── room_detector.py       # Connected-components room segmentation & labeling
│   │   ├── door_window_detector.py# AI mask extraction + arc/gap/triple-line fallback
│   │   ├── boundary.py            # Perimeter wall detection
│   │   ├── load_bearing.py        # Load-bearing vs. partition classification
│   │   ├── warnings.py            # Structural warnings (low/medium/high/critical)
│   │   ├── span_detector.py       # Room span & beam requirement checks
│   │   ├── recommender.py         # Material recommendations by wall type & score
│   │   ├── cost_estimator.py      # INR material + labor + contingency + GST
│   │   ├── report_generator.py    # Structural grade (A+–F) & summary report
│   │   ├── model_3d.py            # Centered 3D scene builder
│   │   ├── export_threejs.py      # Per-run Three.js JSON exporter
│   │   └── runner.py              # Headless pipeline runner & progress callbacks
│   └── runs/                      # Gitignored per-run outputs (model.json + artifacts)
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
├── sample_input/                  # Sample floor-plan images
├── tests/
│   └── test_pipeline.py           # Pytest smoke & unit tests
├── requirements.txt
├── run.py                         # One-step launcher (backend :8000 + frontend :5500)
├── serve_frontend.py              # Standalone static frontend server
└── README.md
```

## Quick Start

### 1. Environment Setup
```bash
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux / macOS
pip install -r requirements.txt
```

### 2. Optional Hybrid AI Configuration (No Manual File Placement Required)
The app runs out-of-the-box with zero extra files or API keys. To enable the optional AI stages, copy `.env.example` to `.env` in the project root:
```ini
GEMINI_API_KEY=your-api-key        # enables room names + automatic scale from dimension text
CUBICASA_AUTO_DOWNLOAD=1           # auto-downloads CubiCasa5k weights on first run (requires torch)
```

### 3. Run Both Servers in One Step
```bash
python run.py
```
- Frontend: `http://127.0.0.1:5500`
- Backend API: `http://127.0.0.1:8000` (Swagger docs at `/docs`)

*(Alternatively, run `uvicorn app:app --reload` inside `backend/` and `python serve_frontend.py 5500` from the root.)*

### 4. Run Tests
```bash
pytest -v
```

### 5. Production Deployment (Docker + Nginx)
1. Copy `.env.example` to `.env` (set `CUBICASA_AUTO_DOWNLOAD=1` to auto-download PlanFormer weights on first run).
2. Build and start both containers:
   ```bash
   docker compose up -d --build
   ```
   - Nginx serves `frontend/` on port `80` and proxies `/upload`, `/status`, `/runs`, `/health`, and `/docs` to `backend:8000` (`--workers 1`).
   - To build without PyTorch/PlanFormer (lightweight OpenCV-only image), set `INSTALL_PLANFORMER: "0"` in `docker-compose.yml`.

## API Overview

- `GET /` — Service info and endpoint list
- `GET /health` — Health check (`{"status": "ok", "version": "2.0.0"}`)
- `POST /upload` — Accepts `multipart/form-data` (`file`, max `15 MB`, `PNG/JPG/BMP/TIFF`) and query params `pixel_to_meter`, `skip_text_filter`, `auto_scale`, `debug`, `sync`. Returns `202` with `run_id` (or `200` when `sync=true`, `422` if no walls/rooms detected).
- `GET /status/{run_id}` — Real-time pipeline stage progress and final analysis payload (`model_url`, `ai_metadata`, `structural_grade`, `cost_estimation`, `structural_warnings`, `span_analysis`, `rooms`, `report`).
- `GET /runs/{run_id}/model.json` — Static Three.js 3D scene JSON for that run.

## Important Notes

- This system is intended for **preliminary** structural analysis only.
- Generated recommendations, grades, and INR cost estimates must be reviewed by a licensed structural engineer before real-world construction.

## License

ISC
