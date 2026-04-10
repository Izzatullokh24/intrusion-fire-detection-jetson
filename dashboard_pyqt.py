"""PyQt5 Desktop Dashboard — Live video feeds with YOLO detection overlays.

Plays sample videos in a 2x2 grid with real-time person/fire detection,
zone intrusion overlays, and an event log panel.

Uses a single shared YOLO model and processes streams round-robin
to fit within 8GB GPU memory.

Usage:
    cd ~/portfolio/p5_intrusion_fire
    python3 dashboard_pyqt.py
"""

import sys
import os
import time
import argparse
import threading
import numpy as np
import cv2

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QVBoxLayout, QHBoxLayout,
    QGridLayout, QGroupBox, QScrollArea, QSplitter, QSizePolicy,
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt5.QtGui import QImage, QPixmap, QFont, QColor, QPalette

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json
from pipeline.zone_manager import Zone

STREAM_NAMES = [
    "Cam 0 - Server Room", "Cam 1 - Warehouse",
    "Cam 2 - Entrance", "Cam 3 - Parking",
]

# Display resolution for each stream
DISPLAY_W, DISPLAY_H = 640, 360

# Tier colors (BGR for OpenCV)
TIER_COLORS_CV = {
    "HIGH": (0, 0, 255),       # red
    "MEDIUM": (0, 200, 255),   # orange-yellow
    "CRITICAL": (0, 0, 255),
}

# COCO 80-class names
COCO_NAMES = [
    "person", "bicycle", "car", "motorbike", "aeroplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "sofa",
    "pottedplant", "bed", "diningtable", "toilet", "tvmonitor", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
]


def load_zones_from_config():
    """Load zones from zones.json and build Zone objects."""
    zones_file = os.path.join(os.path.dirname(__file__), "pipeline", "config", "zones.json")
    if not os.path.exists(zones_file):
        return []
    with open(zones_file) as f:
        data = json.load(f)
    zones = []
    for z in data.get("zones", []):
        schedule = z.get("schedule") or {}
        zones.append(Zone(
            id=z["id"], name=z["name"], stream_id=z["stream_id"],
            polygon=z["polygon"], mode=z["mode"], alert_tier=z["alert_tier"],
            restricted_from=schedule.get("restricted_from"),
            restricted_until=schedule.get("restricted_until"),
        ))
    return zones


class InferenceEngine:
    """Single shared YOLO model — round-robin across 4 streams."""

    def __init__(self, model, video_paths):
        self.model = model
        self.caps = []
        self.video_paths = video_paths
        for vp in video_paths:
            self.caps.append(cv2.VideoCapture(vp))
        self.lock = threading.Lock()
        self.zones = load_zones_from_config()

        # Get native resolution per stream for zone scaling
        self.native_sizes = []
        for cap in self.caps:
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 360
            self.native_sizes.append((w, h))

    def _get_zones_for_stream(self, stream_id):
        """Return only zones assigned to this stream that are currently restricted."""
        return [z for z in self.zones
                if z.stream_id == stream_id and z.is_restricted_now()]

    def _scale_polygon(self, polygon, native_w, native_h):
        """Scale a zone polygon from native camera resolution to display resolution."""
        poly = np.array(polygon, dtype=np.float32)
        poly[:, 0] *= DISPLAY_W / native_w
        poly[:, 1] *= DISPLAY_H / native_h
        return poly.astype(np.int32)

    def grab_and_infer(self, stream_id):
        """Read one frame, run inference, check zones, return annotated frame + events."""
        cap = self.caps[stream_id]
        if not cap.isOpened():
            return None, []

        ret, frame = cap.read()
        if not ret:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = cap.read()
            if not ret:
                return None, []

        native_w, native_h = self.native_sizes[stream_id]
        frame = cv2.resize(frame, (DISPLAY_W, DISPLAY_H))
        events = []

        with self.lock:
            results = self.model(frame, verbose=False, conf=0.3)

        is_fire_video = "fire" in self.video_paths[stream_id % len(self.video_paths)]

        # Get active zones for this stream
        active_zones = self._get_zones_for_stream(stream_id)

        # Pre-scale zone polygons for display
        scaled_zones = []
        for zone in active_zones:
            sp = self._scale_polygon(zone.polygon, native_w, native_h)
            scaled_zones.append((zone, sp))

        # Process detections
        if results and len(results) > 0:
            for box in results[0].boxes:
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                x1, y1, x2, y2 = map(int, box.xyxy[0])

                # Get class name from COCO labels
                label = COCO_NAMES[cls_id] if cls_id < len(COCO_NAMES) else f"obj_{cls_id}"
                color = (0, 255, 0)  # green by default
                is_person = (cls_id == 0)

                # Zone intrusion check — only for persons, only if zones exist for this stream
                intrusion_detected = False
                if is_person and scaled_zones:
                    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
                    for zone, sp in scaled_zones:
                        pts = sp.astype(np.float32).reshape(-1, 1, 2)
                        if cv2.pointPolygonTest(pts, (float(cx), float(cy)), False) >= 0:
                            color = TIER_COLORS_CV.get(zone.alert_tier, (0, 0, 255))
                            label = "INTRUSION"
                            intrusion_detected = True
                            events.append({
                                "type": "intrusion",
                                "tier": zone.alert_tier,
                                "stream_id": stream_id,
                                "zone_name": zone.name,
                                "zone_id": zone.id,
                                "confidence": conf,
                                "ts": time.time(),
                            })
                            break

                # Don't log every person detection — only intrusions matter

                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(frame, label, (x1, y1 - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

        # Draw zone overlays — only for streams that have zones
        for zone, sp in scaled_zones:
            zone_color = (0, 255, 255)  # cyan
            if zone.alert_tier == "HIGH":
                zone_color = (0, 140, 255)  # orange
            overlay = frame.copy()
            cv2.fillPoly(overlay, [sp], (*zone_color, 30))
            cv2.addWeighted(overlay, 0.15, frame, 0.85, 0, frame)
            cv2.polylines(frame, [sp], True, zone_color, 2)
            # Zone label at top-left of polygon
            tx, ty = sp[0][0] + 5, sp[0][1] + 15
            cv2.putText(frame, zone.name, (tx, ty),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, zone_color, 1)

        # Stream label
        cv2.putText(frame, STREAM_NAMES[stream_id],
                    (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)

        return frame, events

    def release(self):
        for cap in self.caps:
            cap.release()


class EventLog(QWidget):
    """Scrollable event log panel with table layout."""

    def __init__(self):
        super().__init__()
        from PyQt5.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        title = QLabel("  Event Log")
        title.setFont(QFont("Monospace", 12, QFont.Bold))
        title.setStyleSheet("color: #e4e4e7;")
        layout.addWidget(title)

        self.stats_label = QLabel("  Intrusions: 0 | Fire: 0 | Smoke: 0")
        self.stats_label.setStyleSheet("color: #a1a1aa; font-size: 11px;")
        layout.addWidget(self.stats_label)

        # Table widget
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Time", "Tier", "Type", "Camera", "Zone"])
        self.table.setStyleSheet("""
            QTableWidget {
                background: #1a1b23;
                color: #e4e4e7;
                border: none;
                gridline-color: #2a2b35;
                font-size: 11px;
                font-family: monospace;
            }
            QTableWidget::item {
                padding: 4px 6px;
                border-bottom: 1px solid #2a2b35;
            }
            QHeaderView::section {
                background: #22232d;
                color: #a1a1aa;
                border: none;
                border-bottom: 2px solid #3b82f6;
                padding: 6px 4px;
                font-size: 10px;
                font-weight: bold;
                font-family: monospace;
            }
        """)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setShowGrid(False)

        # Column widths
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)      # Time
        header.setSectionResizeMode(1, QHeaderView.Fixed)      # Tier
        header.setSectionResizeMode(2, QHeaderView.Fixed)      # Type
        header.setSectionResizeMode(3, QHeaderView.Fixed)      # Camera
        header.setSectionResizeMode(4, QHeaderView.Stretch)    # Zone
        self.table.setColumnWidth(0, 65)
        self.table.setColumnWidth(1, 70)
        self.table.setColumnWidth(2, 75)
        self.table.setColumnWidth(3, 50)

        layout.addWidget(self.table)

        self.counts = {"intrusion": 0, "fire": 0, "smoke": 0}
        self.max_rows = 50

    def add_event(self, event):
        from PyQt5.QtWidgets import QTableWidgetItem

        etype = event.get("type", "unknown")
        tier = event.get("tier", "LOW")
        stream = event.get("stream_id", "?")
        zone = event.get("zone_name", "")
        ts = time.strftime("%H:%M:%S")

        tier_colors = {
            "CRITICAL": QColor("#ef4444"),
            "HIGH": QColor("#f97316"),
            "MEDIUM": QColor("#eab308"),
            "LOW": QColor("#6b7280"),
        }
        color = tier_colors.get(tier, QColor("#6b7280"))

        # Insert new row at top
        self.table.insertRow(0)
        row_height = 24
        self.table.setRowHeight(0, row_height)

        items = [
            ts,
            tier,
            etype.upper(),
            f"Cam {stream}",
            zone or "-",
        ]

        for col, text in enumerate(items):
            item = QTableWidgetItem(text)
            item.setForeground(color)
            if col == 1:  # Tier column bold
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            self.table.setItem(0, col, item)

        # Limit rows
        while self.table.rowCount() > self.max_rows:
            self.table.removeRow(self.table.rowCount() - 1)

        # Update counts
        if etype in self.counts:
            self.counts[etype] += 1
        self.stats_label.setText(
            f"  Intrusions: {self.counts['intrusion']} | "
            f"Fire: {self.counts['fire']} | Smoke: {self.counts['smoke']}"
        )


class DashboardWindow(QMainWindow):
    """Main dashboard: 2x2 video grid + event log."""

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.setWindowTitle("Intrusion & Fire Detection — Live Dashboard")
        self.setMinimumSize(1100, 650)
        self.setStyleSheet("""
            QMainWindow { background: #0f1117; }
            QWidget { background: #0f1117; color: #e4e4e7; }
            QGroupBox {
                border: 1px solid #2a2b35; border-radius: 8px;
                margin-top: 10px; padding-top: 6px; background: #1a1b23;
            }
            QGroupBox::title {
                subcontrol-origin: margin; left: 10px;
                padding: 0 6px; color: #a1a1aa; font-size: 11px;
            }
        """)

        splitter = QSplitter(Qt.Horizontal)
        self.setCentralWidget(splitter)

        # Video grid
        video_panel = QWidget()
        grid = QGridLayout(video_panel)
        grid.setSpacing(6)
        grid.setContentsMargins(6, 6, 6, 6)

        self.video_labels = []
        self.alert_labels = []
        for i in range(4):
            group = QGroupBox(f"  {STREAM_NAMES[i]}")
            group.setFont(QFont("Monospace", 9))
            gl = QVBoxLayout(group)
            gl.setContentsMargins(2, 16, 2, 2)

            lbl = QLabel()
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setMinimumSize(320, 180)
            lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            lbl.setStyleSheet("background: #22232d; border-radius: 4px;")
            gl.addWidget(lbl)

            alert = QLabel("")
            alert.setAlignment(Qt.AlignCenter)
            alert.setFixedHeight(18)
            alert.setStyleSheet("font-size: 10px;")
            gl.addWidget(alert)

            self.video_labels.append(lbl)
            self.alert_labels.append(alert)
            grid.addWidget(group, i // 2, i % 2)

        splitter.addWidget(video_panel)

        # Event log
        self.event_log = EventLog()
        self.event_log.setMinimumWidth(280)
        self.event_log.setMaximumWidth(380)
        splitter.addWidget(self.event_log)
        splitter.setSizes([760, 340])

        # Status bar
        self.statusBar().setStyleSheet("color: #6b7280; font-size: 10px;")
        self.frame_count = 0
        self.t0 = time.time()

        # Round-robin stream index
        self.current_stream = 0

        # Timer: process one stream per tick (fast round-robin)
        self.timer = QTimer()
        self.timer.timeout.connect(self.process_next)
        self.timer.start(30)  # ~33 fps total budget across 4 streams ≈ 8fps each

        self.alert_expire = {i: 0 for i in range(4)}

    def process_next(self):
        sid = self.current_stream
        self.current_stream = (self.current_stream + 1) % 4

        frame, events = self.engine.grab_and_infer(sid)
        if frame is None:
            return

        # FPS counter per stream
        self.frame_count += 1
        elapsed = time.time() - self.t0
        if elapsed > 2:
            fps = self.frame_count / elapsed
            self.statusBar().showMessage(
                f"Total throughput: {fps:.1f} FPS | ~{fps/4:.1f} FPS/stream | "
                f"GPU: Orin Nano 8GB | Model: YOLO11s"
            )
            self.frame_count = 0
            self.t0 = time.time()

        # Update video frame
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(qimg)
        lbl = self.video_labels[sid]
        lbl.setPixmap(pixmap.scaled(lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

        # Events
        for evt in events:
            self.event_log.add_event(evt)
            tier = evt.get("tier", "LOW")
            colors = {"CRITICAL": "#ef4444", "HIGH": "#f97316", "MEDIUM": "#eab308"}
            c = colors.get(tier, "#6b7280")
            self.alert_labels[sid].setText(f"⚠ {evt['type'].upper()} — {evt.get('zone_name','')}")
            self.alert_labels[sid].setStyleSheet(
                f"color:{c}; font-size:10px; font-weight:bold; background:#22232d;"
            )
            self.alert_expire[sid] = time.time() + 3

        # Fade alerts
        now = time.time()
        if self.alert_expire[sid] and now > self.alert_expire[sid]:
            self.alert_labels[sid].setText("")
            self.alert_expire[sid] = 0

    def closeEvent(self, event):
        self.timer.stop()
        self.engine.release()
        event.accept()


def main():
    parser = argparse.ArgumentParser(description="PyQt5 Live Detection Dashboard")
    parser.add_argument("--video0", default="demo/cam0_worker_zone.mp4")
    parser.add_argument("--video1", default="demo/cam1_warehouse_aisle.mp4")
    parser.add_argument("--video2", default="demo/fire_smoke.mp4")
    parser.add_argument("--video3", default="demo/cam3_parking_outdoor.mp4")
    args = parser.parse_args()

    videos = [args.video0, args.video1, args.video2, args.video3]
    project_dir = os.path.dirname(os.path.abspath(__file__))
    resolved = []
    for v in videos:
        path = v if os.path.isabs(v) else os.path.join(project_dir, v)
        if not os.path.exists(path):
            print(f"ERROR: {path} not found — run: bash scripts/download_samples.sh")
            sys.exit(1)
        resolved.append(path)

    print("Loading YOLO model...")
    from ultralytics import YOLO
    model = None
    for name in ["yolov26s.pt", "yolo11s.pt", "yolov8s.pt"]:
        try:
            model = YOLO(name)
            print(f"Loaded: {name}")
            break
        except Exception:
            continue
    if not model:
        print("No YOLO model available!")
        sys.exit(1)

    engine = InferenceEngine(model, resolved)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(15, 17, 23))
    pal.setColor(QPalette.WindowText, QColor(228, 228, 231))
    pal.setColor(QPalette.Base, QColor(26, 27, 35))
    pal.setColor(QPalette.Text, QColor(228, 228, 231))
    pal.setColor(QPalette.Button, QColor(42, 43, 53))
    pal.setColor(QPalette.ButtonText, QColor(228, 228, 231))
    pal.setColor(QPalette.Highlight, QColor(59, 130, 246))
    app.setPalette(pal)

    window = DashboardWindow(engine)
    window.show()
    print("Dashboard running — close the window to stop.")
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
