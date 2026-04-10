#!/usr/bin/env bash
set -euo pipefail

DEMO_DIR="$(cd "$(dirname "$0")/.." && pwd)/demo"
mkdir -p "$DEMO_DIR"
cd "$DEMO_DIR"

echo "=== Downloading Sample Test Videos ==="

# Person walking (Intel sample — CC-BY-4.0)
if [ ! -f "person_walking.mp4" ]; then
    echo "[1/3] Downloading person_walking.mp4 (people detection)..."
    wget -q --show-progress -O person_walking.mp4 \
        "https://github.com/intel-iot-devkit/sample-videos/raw/master/people-detection.mp4"
else
    echo "[1/3] person_walking.mp4 already exists"
fi

# Person at entrance (Intel sample — CC-BY-4.0)
if [ ! -f "person_entrance.mp4" ]; then
    echo "[2/3] Downloading person_entrance.mp4 (one-by-one detection)..."
    wget -q --show-progress -O person_entrance.mp4 \
        "https://github.com/intel-iot-devkit/sample-videos/raw/master/one-by-one-person-detection.mp4"
else
    echo "[2/3] person_entrance.mp4 already exists"
fi

# Fire/smoke (Abonia1 YOLOv8 demo — GitHub)
if [ ! -f "fire_smoke.mp4" ]; then
    echo "[3/3] Downloading fire_smoke.mp4 (fire detection demo)..."
    wget -q --show-progress -O fire_smoke.mp4 \
        "https://github.com/Abonia1/YOLOv8-Fire-and-Smoke-Detection/raw/main/demo.mp4"
else
    echo "[3/3] fire_smoke.mp4 already exists"
fi

echo ""
echo "=== Download Complete ==="
ls -lh "$DEMO_DIR"/*.mp4
echo ""
echo "Sources:"
echo "  person videos: https://github.com/intel-iot-devkit/sample-videos (CC-BY-4.0)"
echo "  fire video:    https://github.com/Abonia1/YOLOv8-Fire-and-Smoke-Detection"
