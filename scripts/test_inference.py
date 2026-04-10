"""Test YOLOv26s inference on sample videos — validates detection before DeepStream.

Runs person detection and fire/smoke detection on sample videos using
ultralytics directly. Outputs annotated videos and timing results.

Usage:
    cd ~/portfolio/p5_intrusion_fire
    python3 scripts/test_inference.py

    # Person detection only
    python3 scripts/test_inference.py --mode person

    # Fire detection only
    python3 scripts/test_inference.py --mode fire

    # Specify custom video
    python3 scripts/test_inference.py --video demo/custom.mp4 --mode person
"""

import argparse
import json
import time
import sys
import os
from pathlib import Path

import cv2
import numpy as np

PROJECT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_DIR))

DEMO_DIR = PROJECT_DIR / "demo"
RESULTS_DIR = PROJECT_DIR / "demo" / "results"

# Zone polygon for intrusion testing (matches zones.json server_room)
TEST_ZONE_POLYGON = np.array([[120, 80], [640, 80], [640, 480], [120, 480]], dtype=np.float32)


def _resolve_model_name():
    """Find the best available YOLO model (prefer yolov26s, fallback to yolo11s/yolov8s)."""
    from ultralytics import YOLO
    for name in ["yolov26s.pt", "yolo11s.pt", "yolov8s.pt"]:
        try:
            model = YOLO(name)
            return model, name
        except Exception:
            continue
    raise RuntimeError("No YOLO model available")


def load_model(mode: str):
    """Load YOLO model — person (COCO) or fire (custom)."""
    from ultralytics import YOLO

    if mode == "person":
        model, name = _resolve_model_name()
        print(f"[Model] Loaded {name} (COCO pretrained) for person detection")
        return model, {0: "person"}  # Only care about class 0
    elif mode == "fire":
        # Check for fine-tuned fire model first
        fire_weights = PROJECT_DIR / "model" / "engine" / "fire_yolov26s_best.pt"
        if fire_weights.exists():
            print(f"[Model] Loading fine-tuned fire model: {fire_weights}")
            model = YOLO(str(fire_weights))
            return model, {0: "fire", 1: "smoke"}
        else:
            print("[Model] No fire model found. Using COCO model (fire not in COCO).")
            print("        To test fire detection, train on D-Fire dataset first:")
            print("        python3 model/export_fire_yolov26.py --train --data <dfire.yaml>")
            print()
            print("        Running person detection on fire video instead...")
            model, name = _resolve_model_name()
            return model, {0: "person"}
    else:
        raise ValueError(f"Unknown mode: {mode}")


def point_in_polygon(cx, cy, polygon):
    """Check if center point is inside the test zone polygon."""
    pts = polygon.reshape(-1, 1, 2)
    return cv2.pointPolygonTest(pts, (float(cx), float(cy)), False) >= 0


def process_video(model, video_path: str, class_map: dict, mode: str, save_output: bool = True):
    """Run inference on a video file and report results."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"  ERROR: Cannot open {video_path}")
        return None

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    video_name = Path(video_path).stem

    print(f"\n  Video: {video_path}")
    print(f"  Resolution: {width}x{height} @ {fps:.1f} fps, {total_frames} frames")

    # Output video writer
    writer = None
    output_path = None
    if save_output:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        output_path = str(RESULTS_DIR / f"{video_name}_{mode}_annotated.mp4")
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    # Inference tracking
    frame_times = []
    all_detections = []
    intrusion_events = []
    frame_idx = 0
    target_classes = list(class_map.keys())

    print(f"  Processing...")

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        t0 = time.perf_counter()
        results = model(frame, verbose=False, conf=0.3)
        t1 = time.perf_counter()

        inference_ms = (t1 - t0) * 1000
        frame_times.append(inference_ms)

        # Extract detections
        frame_dets = []
        if results and len(results) > 0:
            for box in results[0].boxes:
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                x1, y1, x2, y2 = map(float, box.xyxy[0])

                # Filter to target classes
                if mode == "person" and cls_id != 0:
                    continue

                label = class_map.get(cls_id, f"class_{cls_id}")
                det = {
                    "class_id": cls_id,
                    "label": label,
                    "confidence": round(conf, 3),
                    "bbox": [round(x1), round(y1), round(x2), round(y2)],
                    "frame": frame_idx,
                }
                frame_dets.append(det)

                # Draw bbox
                color = (0, 0, 255) if label == "fire" else \
                        (0, 165, 255) if label == "smoke" else \
                        (0, 255, 0)
                cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
                cv2.putText(frame, f"{label} {conf:.2f}",
                            (int(x1), int(y1) - 8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

                # Check zone intrusion for person mode
                if mode == "person" and cls_id == 0:
                    cx = (x1 + x2) / 2
                    cy = (y1 + y2) / 2
                    if point_in_polygon(cx, cy, TEST_ZONE_POLYGON):
                        intrusion_events.append({
                            "frame": frame_idx,
                            "confidence": round(conf, 3),
                            "center": [round(cx), round(cy)],
                        })
                        cv2.putText(frame, "INTRUSION!", (int(x1), int(y2) + 20),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

        all_detections.extend(frame_dets)

        # Draw zone polygon (person mode)
        if mode == "person":
            cv2.polylines(frame, [TEST_ZONE_POLYGON.astype(int)], True, (255, 255, 0), 2)
            cv2.putText(frame, "RESTRICTED ZONE", (125, 75),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)

        # FPS overlay
        cv2.putText(frame, f"Inference: {inference_ms:.1f}ms ({1000/inference_ms:.1f} FPS)",
                    (10, height - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        if writer:
            writer.write(frame)
        frame_idx += 1

        # Progress every 100 frames
        if frame_idx % 100 == 0:
            print(f"    Frame {frame_idx}/{total_frames} "
                  f"({frame_idx/total_frames*100:.0f}%) "
                  f"avg: {np.mean(frame_times[-100:]):.1f}ms")

    cap.release()
    if writer:
        writer.release()

    # Compute stats
    frame_times_np = np.array(frame_times)
    stats = {
        "video": str(video_path),
        "mode": mode,
        "resolution": f"{width}x{height}",
        "total_frames": total_frames,
        "fps_video": round(fps, 1),
        "inference_ms": {
            "mean": round(float(np.mean(frame_times_np)), 1),
            "median": round(float(np.median(frame_times_np)), 1),
            "p95": round(float(np.percentile(frame_times_np, 95)), 1),
            "min": round(float(np.min(frame_times_np)), 1),
            "max": round(float(np.max(frame_times_np)), 1),
        },
        "effective_fps": round(1000.0 / float(np.mean(frame_times_np)), 1),
        "total_detections": len(all_detections),
        "unique_frames_with_detections": len(set(d["frame"] for d in all_detections)),
        "output_video": output_path,
    }

    if mode == "person":
        stats["intrusion_events"] = len(intrusion_events)

    # Print summary
    print(f"\n  --- Results: {video_name} ({mode}) ---")
    print(f"  Avg inference:  {stats['inference_ms']['mean']:.1f} ms")
    print(f"  Median:         {stats['inference_ms']['median']:.1f} ms")
    print(f"  P95:            {stats['inference_ms']['p95']:.1f} ms")
    print(f"  Effective FPS:  {stats['effective_fps']:.1f}")
    print(f"  Detections:     {stats['total_detections']} across {stats['unique_frames_with_detections']} frames")
    if mode == "person":
        print(f"  Zone intrusions: {stats.get('intrusion_events', 0)}")
    if output_path:
        print(f"  Annotated video: {output_path}")

    return stats


def main():
    parser = argparse.ArgumentParser(description="Test YOLOv26s on sample videos")
    parser.add_argument("--mode", choices=["person", "fire", "all"], default="all",
                        help="Detection mode")
    parser.add_argument("--video", type=str, help="Specific video file to test")
    parser.add_argument("--no-save", action="store_true", help="Don't save annotated videos")
    args = parser.parse_args()

    print("=" * 60)
    print("  Intrusion & Fire Detection — Inference Test")
    print("  Device: Jetson Orin Nano 8GB")
    print("  Model: YOLOv26s")
    print("=" * 60)

    all_results = []

    if args.mode in ("person", "all"):
        model, class_map = load_model("person")

        if args.video:
            videos = [args.video]
        else:
            videos = [
                str(DEMO_DIR / "person_walking.mp4"),
                str(DEMO_DIR / "person_entrance.mp4"),
            ]

        for v in videos:
            if not Path(v).exists():
                print(f"\n  SKIP: {v} not found. Run: bash scripts/download_samples.sh")
                continue
            result = process_video(model, v, class_map, "person", save_output=not args.no_save)
            if result:
                all_results.append(result)

    if args.mode in ("fire", "all"):
        model, class_map = load_model("fire")

        if args.video:
            videos = [args.video]
        else:
            videos = [str(DEMO_DIR / "fire_smoke.mp4")]

        for v in videos:
            if not Path(v).exists():
                print(f"\n  SKIP: {v} not found. Run: bash scripts/download_samples.sh")
                continue
            result = process_video(model, v, class_map, "fire", save_output=not args.no_save)
            if result:
                all_results.append(result)

    # Save results
    if all_results:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        results_file = RESULTS_DIR / "test_results.json"
        with open(results_file, "w") as f:
            json.dump(all_results, f, indent=2)

        print(f"\n{'=' * 60}")
        print(f"  All results saved to: {results_file}")

        # Performance summary
        print(f"\n  === Performance Summary ===")
        for r in all_results:
            vid = Path(r["video"]).stem
            print(f"  {vid} ({r['mode']}): "
                  f"{r['inference_ms']['mean']:.1f}ms avg, "
                  f"{r['effective_fps']:.1f} FPS, "
                  f"{r['total_detections']} detections")

        avg_ms = np.mean([r["inference_ms"]["mean"] for r in all_results])
        avg_fps = np.mean([r["effective_fps"] for r in all_results])
        print(f"\n  Overall: {avg_ms:.1f}ms avg, {avg_fps:.1f} FPS")

        if avg_ms < 50:
            print("  Verdict: EXCELLENT — well within real-time")
        elif avg_ms < 100:
            print("  Verdict: GOOD — suitable for real-time multi-stream")
        elif avg_ms < 200:
            print("  Verdict: OK — usable with DeepStream batching")
        else:
            print("  Verdict: SLOW — consider smaller model (yolov26n)")
        print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
