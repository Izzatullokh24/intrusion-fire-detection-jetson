#!/usr/bin/env bash
set -euo pipefail

# Simulate 4 RTSP camera streams using MediaMTX + ffmpeg
# Requires: mediamtx binary and sample video files

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
MEDIAMTX_BIN="${MEDIAMTX_BIN:-./mediamtx}"

# Sample videos — replace with your own security footage
VIDEO_DIR="${VIDEO_DIR:-$PROJECT_DIR/demo}"
VIDEO_FILE="${VIDEO_FILE:-sample_security.mp4}"

echo "=== RTSP Stream Simulator ==="

# Check for mediamtx
if ! command -v mediamtx &>/dev/null && [ ! -f "$MEDIAMTX_BIN" ]; then
    echo "MediaMTX not found. Installing..."
    wget -q https://github.com/bluenviron/mediamtx/releases/latest/download/mediamtx_linux_arm64v8.tar.gz
    tar xzf mediamtx_linux_arm64v8.tar.gz
    rm mediamtx_linux_arm64v8.tar.gz
    MEDIAMTX_BIN="./mediamtx"
fi

# Start MediaMTX RTSP server
echo "[1/2] Starting MediaMTX RTSP server on port 8554..."
$MEDIAMTX_BIN &
MEDIAMTX_PID=$!
sleep 2

# Publish 4 streams from video file(s)
echo "[2/2] Publishing test streams..."
mkdir -p "$VIDEO_DIR"

if [ ! -f "$VIDEO_DIR/$VIDEO_FILE" ]; then
    echo "No test video found at $VIDEO_DIR/$VIDEO_FILE"
    echo "Creating a test pattern video..."
    ffmpeg -y -f lavfi -i testsrc=duration=60:size=1280x720:rate=15 \
        -f lavfi -i sine=frequency=440:duration=60 \
        -c:v libx264 -preset ultrafast -pix_fmt yuv420p \
        -c:a aac -shortest \
        "$VIDEO_DIR/$VIDEO_FILE" 2>/dev/null
fi

for i in 0 1 2 3; do
    echo "  Publishing rtsp://localhost:8554/cam$i"
    ffmpeg -re -stream_loop -1 -i "$VIDEO_DIR/$VIDEO_FILE" \
        -c copy -f rtsp "rtsp://localhost:8554/cam$i" \
        -loglevel quiet &
done

echo ""
echo "=== 4 RTSP streams running ==="
echo "  rtsp://localhost:8554/cam0"
echo "  rtsp://localhost:8554/cam1"
echo "  rtsp://localhost:8554/cam2"
echo "  rtsp://localhost:8554/cam3"
echo ""
echo "Press Ctrl+C to stop all streams"

trap "kill $MEDIAMTX_PID 2>/dev/null; pkill -f 'ffmpeg.*rtsp.*cam' 2>/dev/null; echo 'Stopped.'" EXIT
wait
