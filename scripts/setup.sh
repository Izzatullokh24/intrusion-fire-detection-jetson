#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR"

echo "=== Intrusion & Fire Detection — Setup ==="

# 1. Python dependencies
echo "[1/7] Installing Python dependencies..."
pip3 install --break-system-packages -r requirements.txt

# 2. Node.js dependencies for dashboard
echo "[2/7] Installing dashboard dependencies..."
cd dashboard && npm install && cd ..

# 3. Create directories
echo "[3/7] Creating data directories..."
mkdir -p snapshots data model/engine demo

# 4. Clone DeepStream-Yolo
echo "[4/7] Setting up DeepStream-Yolo..."
if [ ! -d "DeepStream-Yolo" ]; then
    git clone https://github.com/marcoslucianops/DeepStream-Yolo.git
else
    echo "  DeepStream-Yolo already cloned"
fi

# 5. Build DeepStream-Yolo custom parser
echo "[5/7] Building DeepStream-Yolo custom parser..."
CUDA_VER=$(nvcc --version 2>/dev/null | grep "release" | sed 's/.*release //' | sed 's/,.*//' || echo "12.6")
echo "  Detected CUDA: $CUDA_VER"
export CUDA_VER
if [ -f "DeepStream-Yolo/nvdsinfer_custom_impl_Yolo/libnvdsinfer_custom_impl_Yolo.so" ]; then
    echo "  Custom parser already built"
else
    make -C DeepStream-Yolo/nvdsinfer_custom_impl_Yolo clean
    make -C DeepStream-Yolo/nvdsinfer_custom_impl_Yolo
    echo "  Custom parser built successfully"
fi

# 6. Initialize database
echo "[6/7] Initializing database..."
python3 -c "from backend.db import init_db; init_db(); print('DB initialized')"

# 7. Check models
echo "[7/7] Checking models..."
if [ -f "model/engine/yolov26s_person.onnx" ]; then
    echo "  Person model ONNX exists"
else
    echo "  Person model ONNX NOT found — run: python3 model/export_person_yolov26.py"
fi

if [ -f "model/engine/fire_smoke_yolov26s.onnx" ]; then
    echo "  Fire model ONNX exists"
else
    echo "  Fire model ONNX NOT found — run: python3 model/export_fire_yolov26.py --weights <path>"
fi

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Next steps:"
echo "  1. Export person model:          python3 model/export_person_yolov26.py"
echo "  2. Export fire model:            python3 model/export_fire_yolov26.py --train --data <dfire.yaml>"
echo "  3. Download sample videos:       bash scripts/download_samples.sh"
echo "  4. Start MQTT broker:            mosquitto -d"
echo "  5. Start RTSP streams:           bash scripts/simulate_stream.sh"
echo "  6. Run pipeline:                 python3 -m pipeline.main"
echo "  7. Start backend:               uvicorn backend.api:app --host 0.0.0.0 --port 8000"
echo "  8. Start dashboard:             cd dashboard && npm run dev"
echo ""
echo "Or use Docker:  cd docker && docker compose up --build"
