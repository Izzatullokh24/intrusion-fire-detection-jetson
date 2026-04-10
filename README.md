# Intelligent Intrusion Detection with Fire & Smoke Alerting

Real-time multi-stream security system running on **NVIDIA Jetson Orin Nano 8GB**. Combines person intrusion detection with fire/smoke alerting using dual YOLO models, DeepStream pipeline, and a live PyQt5 dashboard.

Designed to replace expensive cloud-based VMS analytics with an on-device alternative deployable on existing IP camera infrastructure.

![Python](https://img.shields.io/badge/Python-3.10-blue)
![DeepStream](https://img.shields.io/badge/DeepStream-7.x-green)
![YOLO](https://img.shields.io/badge/YOLO-v11s-orange)
![Platform](https://img.shields.io/badge/Platform-Jetson%20Orin%20Nano-red)
![License](https://img.shields.io/badge/License-MIT-lightgrey)

---

## Features

- **Intrusion Detection** -- Person detection + ByteTrack tracking + configurable polygon zones with after-hours scheduling
- **Fire & Smoke Detection** -- Second YOLO model running in parallel, always-on with high-priority alerts
- **Multi-Tier Alert System** -- CRITICAL (fire/GPIO alarm), HIGH (intrusion/webhook+email), MEDIUM (scheduled zone), LOW (monitoring)
- **Schedule-Based Zones** -- Zones activate only during configured hours (e.g., warehouse restricted 20:00-07:00)
- **Live PyQt5 Dashboard** -- 2x2 camera grid with real-time detection overlays + table-based event log
- **React Web Dashboard** -- Browser-based UI with camera grid, event timeline, zone editor, system health
- **FastAPI Backend** -- REST API + WebSocket for live event streaming
- **Docker Deployment** -- Full `docker compose up` deployment with MQTT, pipeline, backend, and dashboard
- **Hot-Reloadable Zones** -- Edit `zones.json` while pipeline runs, changes apply immediately

---

## Architecture

```
[4x RTSP Camera Streams]
         |
  [DeepStream Pipeline]
   |-- nvstreammux (batch-size=4)
   |-- nvinfer Primary (YOLO person, TensorRT FP16)
   |-- nvtracker (ByteTrack)
   |-- nvinfer Secondary (YOLO fire+smoke, TensorRT FP16)
   +-- Custom pad probe:
       |-- Zone intrusion logic (polygon PiP + schedule)
       |-- Fire/smoke event detection
       +-- MQTT publish (intrusion / fire / smoke events)
         |
  [MQTT Broker (Mosquitto)]
         |
  +------+---------------------------+
  |                                  |
[FastAPI Backend]              [Alert Manager]
  |                              |-- CRITICAL: webhook + email + GPIO
  |                              |-- HIGH: webhook + email + MQTT
  |                              +-- MEDIUM: email + MQTT + snapshot
  |
[Dashboard]
  |-- PyQt5: 2x2 live video grid + event table
  +-- React: web-based camera grid + timeline + zone editor
```

---

## Demo

### Live Dashboard (PyQt5)

![Dashboard Preview](demo/dashboard_preview.png)

**[Watch the full demo video](demo/dashboard_demo.mp4)** -- 30-second recording of the live PyQt5 dashboard running on Jetson Orin Nano with 4 simultaneous camera streams and real-time YOLO detection.

| Camera | Scene | Purpose |
|--------|-------|---------|
| Cam 0 - Server Room | Worker in hi-vis vest on factory floor | Intrusion detection (always restricted) |
| Cam 1 - Warehouse | Store aisle with multiple people | After-hours monitoring (20:00-07:00) |
| Cam 2 - Entrance | Fire/smoke footage | Fire & smoke detection |
| Cam 3 - Parking | Outdoor parking lot with vehicles | Perimeter monitoring (no zone) |

### Alert Tier System

| Tier | Triggers | Response | Channels |
|------|----------|----------|----------|
| CRITICAL | Fire detected | < 1s | Webhook + Email + GPIO alarm |
| HIGH | Smoke / always-restricted zone breach | < 2s | Webhook + Email + MQTT |
| MEDIUM | Scheduled zone intrusion | < 5s | Email + MQTT + Snapshot |
| LOW | Monitored area activity | Best effort | DB log |

---

## Performance Benchmarks (Jetson Orin Nano 8GB)

| Video | Resolution | Avg Inference | FPS | Detections |
|-------|-----------|--------------|-----|------------|
| Worker zone (1080p) | 1920x1080 | 42ms | 23.7 | Person + zone intrusion |
| Warehouse aisle (720p) | 720x404 | 36ms | 27.7 | Multiple persons |
| Fire/smoke (1080p) | 1920x1080 | 42ms | 23.7 | Fire detection |
| Parking outdoor (432p) | 768x432 | 40ms | 24.9 | Person + vehicle |

**Overall: ~25 FPS average, 39.5ms per frame -- well within real-time**

---

## Project Structure

```
p5_intrusion_fire/
|-- pipeline/                    # DeepStream inference pipeline
|   |-- main.py                  # Entry point -- builds GStreamer pipeline
|   |-- probe_handler.py         # Pad probe: zone + fire/smoke logic
|   |-- zone_manager.py          # Polygon zones + schedule + PiP
|   |-- fire_event_handler.py    # Fire/smoke detection handler
|   +-- config/
|       |-- deepstream_app.txt   # Pipeline config
|       |-- infer_person.txt     # Primary GIE: person (YOLO + DeepStream-Yolo)
|       |-- infer_fire.txt       # Secondary GIE: fire+smoke
|       |-- tracker_bytetrack.yml
|       +-- zones.json           # Zone definitions (hot-reloadable)
|
|-- model/                       # Model export scripts
|   |-- export_person_yolov26.py # Person model ONNX export
|   +-- export_fire_yolov26.py   # Fire model fine-tune + export
|
|-- backend/                     # FastAPI REST API
|   |-- api.py                   # Endpoints + WebSocket
|   |-- db.py                    # SQLite event/zone storage
|   |-- alerts.py                # Multi-tier alert dispatcher
|   +-- snapshot_manager.py      # Alert snapshot saving
|
|-- dashboard/                   # React web dashboard (Vite)
|   +-- src/
|       |-- App.jsx              # Main app with tab navigation
|       +-- components/
|           |-- CameraGrid.jsx   # 2x2 camera view
|           |-- EventTimeline.jsx # Color-coded event list
|           |-- ZoneEditor.jsx   # Zone CRUD editor
|           +-- SystemHealth.jsx # GPU/RAM/CPU stats
|
|-- dashboard_pyqt.py            # PyQt5 desktop dashboard
|
|-- docker/
|   |-- Dockerfile               # DeepStream 7.0 base image
|   +-- docker-compose.yml       # Full stack: MQTT + pipeline + API + UI
|
|-- scripts/
|   |-- setup.sh                 # One-command setup
|   |-- download_samples.sh      # Download test videos
|   |-- simulate_stream.sh       # RTSP stream simulator (MediaMTX)
|   +-- test_inference.py        # Standalone YOLO benchmark
|
|-- tests/
|   |-- test_zone_logic.py       # Zone polygon + schedule tests
|   +-- test_alert_routing.py    # Alert tier + cooldown tests
|
+-- demo/                        # Sample videos + results
    |-- cam0_worker_zone.mp4
    |-- cam1_warehouse_aisle.mp4
    |-- fire_smoke.mp4
    +-- cam3_parking_outdoor.mp4
```

---

## Quick Start

### Prerequisites
- NVIDIA Jetson Orin Nano 8GB with JetPack 6.x
- Python 3.10+, CUDA 12.6
- DeepStream 7.x SDK (for production pipeline)

### 1. Clone and Setup

```bash
git clone https://github.com/Izzatullokh24/intrusion-fire-detection-jetson.git
cd intrusion-fire-detection-jetson
bash scripts/setup.sh
```

### 2. Download Sample Videos

```bash
bash scripts/download_samples.sh
```

### 3. Run Inference Test

```bash
python3 scripts/test_inference.py
```

### 4. Launch PyQt5 Dashboard (Desktop)

```bash
python3 dashboard_pyqt.py
```

### 5. Launch Web Dashboard

```bash
# Terminal 1: Backend
uvicorn backend.api:app --host 0.0.0.0 --port 8000

# Terminal 2: React frontend
cd dashboard && npm run dev
```

### 6. Docker (Full Stack)

```bash
cd docker && docker compose up --build
```

---

## Zone Configuration

Zones are defined in `pipeline/config/zones.json` and hot-reloaded by the pipeline:

```json
{
  "zones": [
    {
      "id": "server_room",
      "name": "Server Room",
      "stream_id": 0,
      "polygon": [[120,80],[640,80],[640,480],[120,480]],
      "mode": "always_restricted",
      "alert_tier": "HIGH"
    },
    {
      "id": "warehouse_floor",
      "name": "Warehouse Floor",
      "stream_id": 1,
      "polygon": [[0,200],[1280,200],[1280,720],[0,720]],
      "mode": "scheduled",
      "schedule": {
        "restricted_from": "20:00",
        "restricted_until": "07:00"
      },
      "alert_tier": "MEDIUM"
    }
  ]
}
```

**Zone Modes:**
- `always_restricted` -- Alerts fire 24/7 when a person enters the zone
- `scheduled` -- Alerts only during configured hours (supports overnight schedules like 22:00-06:00)

---

## DeepStream-Yolo Integration

This project uses [marcoslucianops/DeepStream-Yolo](https://github.com/marcoslucianops/DeepStream-Yolo) for YOLO model integration with DeepStream:

```bash
# Cloned automatically by setup.sh
git clone https://github.com/marcoslucianops/DeepStream-Yolo.git

# Build custom parser
export CUDA_VER=12.6
make -C DeepStream-Yolo/nvdsinfer_custom_impl_Yolo
```

The custom parser (`libnvdsinfer_custom_impl_Yolo.so`) handles GPU-accelerated bounding box parsing with dynamic batch-size support.

---

## Model Export

### Person Detection (COCO pretrained)

```bash
python3 model/export_person_yolov26.py
```

Exports YOLO model to ONNX with DeepStream-compatible format. TensorRT FP16 engine is auto-generated on first pipeline run.

### Fire/Smoke Detection (Fine-tuned on D-Fire)

```bash
# Download D-Fire dataset: https://github.com/gaiasd/DFireDataset
python3 model/export_fire_yolov26.py --train --data /path/to/dfire.yaml --epochs 50
```

---

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/events` | GET | Event history with filters (type, tier, stream) |
| `/api/events/stats` | GET | Aggregated event counts |
| `/api/zones` | GET | Current zone configuration |
| `/api/zones` | PUT | Update zone configuration |
| `/api/zones/{id}` | DELETE | Remove a zone |
| `/api/snapshots` | GET | Alert snapshots with images |
| `/api/health` | GET | GPU temp, RAM, CPU usage |
| `/ws/events` | WS | Live event stream via WebSocket |

---

## Tests

```bash
# Run all tests (28 tests)
python3 -m pytest tests/ -v

# Zone logic tests
python3 -m pytest tests/test_zone_logic.py -v

# Alert routing tests
python3 -m pytest tests/test_alert_routing.py -v
```

**28/28 tests passing** -- covers zone polygon PiP, schedule logic, intrusion detection, alert tier routing, cooldown logic, and fire event handling.

---

## Technology Stack

| Component | Technology |
|-----------|-----------|
| Inference | YOLO (ultralytics) + TensorRT FP16 |
| Pipeline | NVIDIA DeepStream 7.x + GStreamer |
| YOLO Parser | [DeepStream-Yolo](https://github.com/marcoslucianops/DeepStream-Yolo) |
| Tracking | ByteTrack (nvtracker) |
| Backend | FastAPI + SQLite + WebSocket |
| Desktop UI | PyQt5 + OpenCV |
| Web UI | React + Vite + Recharts |
| Messaging | MQTT (Mosquitto) |
| Alerts | Email (SMTP) + Webhook + GPIO |
| Deployment | Docker Compose + NVIDIA runtime |
| Platform | Jetson Orin Nano 8GB, JetPack 6.x |

---

## Use Cases

- **Warehouse & Factory** -- After-hours intrusion detection, restricted area monitoring
- **Data Centers** -- Server room access control with always-on alerting
- **Retail Stores** -- Perimeter security, back-of-house monitoring
- **Industrial Sites** -- Fire/smoke detection in warehouses, chemical storage
- **Building Management** -- Multi-camera security with centralized dashboard

---

## Key Selling Points

- **On-Device Processing** -- Video never leaves the premises (GDPR/PDPA compliant)
- **Multi-Model Pipeline** -- Person + fire/smoke detection running simultaneously
- **Schedule-Aware** -- Zones activate only during configured hours, reducing false alerts
- **Sub-Second Alerts** -- CRITICAL fire alerts in < 1 second
- **Camera Agnostic** -- Works with any RTSP camera (Hikvision, Dahua, Axis, etc.)
- **Low Power** -- 10-15W total system power on Jetson Orin Nano

---

## License

MIT License

---

## Author

**Izzatullokh** -- Edge AI Engineer specializing in computer vision on NVIDIA Jetson platforms.

- GitHub: [@Izzatullokh24](https://github.com/Izzatullokh24)
