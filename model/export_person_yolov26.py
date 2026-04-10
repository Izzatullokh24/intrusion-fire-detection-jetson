"""Export YOLOv26s person detection model to ONNX via DeepStream-Yolo.

Uses marcoslucianops/DeepStream-Yolo export script for proper
DeepStream-compatible ONNX output with GPU post-processing.

Usage:
    cd ~/portfolio/p5_intrusion_fire
    python3 model/export_person_yolov26.py

Prerequisites:
    pip3 install ultralytics onnx onnxsim onnxruntime
    git clone https://github.com/marcoslucianops/DeepStream-Yolo.git
"""

import os
import sys
import subprocess
import shutil
from pathlib import Path

PROJECT_DIR = Path(__file__).parent.parent
DS_YOLO_DIR = PROJECT_DIR / "DeepStream-Yolo"
ENGINE_DIR = Path(__file__).parent / "engine"
MODEL_NAME = "yolov26s"
EXPORT_SIZE = 640


def check_deepstream_yolo():
    """Ensure DeepStream-Yolo repo is cloned."""
    if not DS_YOLO_DIR.exists():
        print(f"[Setup] Cloning DeepStream-Yolo to {DS_YOLO_DIR}...")
        subprocess.run(
            ["git", "clone", "https://github.com/marcoslucianops/DeepStream-Yolo.git",
             str(DS_YOLO_DIR)],
            check=True,
        )
    else:
        print(f"[Setup] DeepStream-Yolo found at {DS_YOLO_DIR}")


def download_model():
    """Download YOLOv26s pretrained weights if not present."""
    from ultralytics import YOLO
    pt_path = ENGINE_DIR / f"{MODEL_NAME}.pt"
    if not pt_path.exists():
        print(f"[1/4] Downloading {MODEL_NAME} pretrained weights...")
        model = YOLO(f"{MODEL_NAME}.pt")
        # ultralytics downloads to current dir or cache
        default_pt = Path(f"{MODEL_NAME}.pt")
        if default_pt.exists():
            shutil.move(str(default_pt), str(pt_path))
        else:
            # Check ultralytics cache
            import glob
            cache_files = glob.glob(os.path.expanduser(f"~/.cache/ultralytics/**/{MODEL_NAME}.pt"), recursive=True)
            if cache_files:
                shutil.copy(cache_files[0], str(pt_path))
        print(f"  Weights saved to {pt_path}")
    else:
        print(f"[1/4] Weights already exist: {pt_path}")
    return pt_path


def export_onnx(pt_path: Path) -> Path:
    """Export to ONNX using DeepStream-Yolo's export script."""
    onnx_path = ENGINE_DIR / f"{MODEL_NAME}_person.onnx"

    # Check if DeepStream-Yolo has a specific export script for this model
    # Fall back to ultralytics export with DeepStream-compatible settings
    print(f"[2/4] Exporting {MODEL_NAME} to ONNX for DeepStream...")

    # Use DeepStream-Yolo export if available, otherwise ultralytics
    export_script = DS_YOLO_DIR / "utils" / "export_yoloV8.py"
    if export_script.exists():
        print(f"  Using DeepStream-Yolo export script: {export_script}")
        subprocess.run(
            [sys.executable, str(export_script),
             "-w", str(pt_path),
             "-s", str(EXPORT_SIZE),
             "--dynamic"],
            cwd=str(DS_YOLO_DIR),
            check=True,
        )
        # Find the generated ONNX
        generated = list(DS_YOLO_DIR.glob(f"{MODEL_NAME}*.onnx"))
        if generated:
            shutil.move(str(generated[0]), str(onnx_path))
    else:
        print(f"  DeepStream-Yolo export script not found, using ultralytics export...")
        from ultralytics import YOLO
        model = YOLO(str(pt_path))
        model.export(
            format="onnx",
            imgsz=EXPORT_SIZE,
            simplify=True,
            opset=16,
            dynamic=True,
        )
        default_onnx = pt_path.with_suffix(".onnx")
        if default_onnx.exists():
            shutil.move(str(default_onnx), str(onnx_path))

    if onnx_path.exists():
        print(f"  ONNX exported: {onnx_path} ({onnx_path.stat().st_size / 1e6:.1f} MB)")
    else:
        print("  ERROR: ONNX export failed!")
        sys.exit(1)

    return onnx_path


def build_custom_parser():
    """Build DeepStream-Yolo custom parser library."""
    lib_path = DS_YOLO_DIR / "nvdsinfer_custom_impl_Yolo" / "libnvdsinfer_custom_impl_Yolo.so"
    if lib_path.exists():
        print(f"[3/4] Custom parser already built: {lib_path}")
        return

    print(f"[3/4] Building DeepStream-Yolo custom parser...")
    # Detect CUDA version
    cuda_ver = "12.6"  # JetPack 6 default
    try:
        result = subprocess.run(["nvcc", "--version"], capture_output=True, text=True)
        for line in result.stdout.split("\n"):
            if "release" in line:
                parts = line.split("release")[1].strip().split(",")[0]
                cuda_ver = parts.strip()
                break
    except Exception:
        pass

    env = os.environ.copy()
    env["CUDA_VER"] = cuda_ver
    subprocess.run(
        ["make", "-C", "nvdsinfer_custom_impl_Yolo", "clean"],
        cwd=str(DS_YOLO_DIR), env=env,
    )
    subprocess.run(
        ["make", "-C", "nvdsinfer_custom_impl_Yolo"],
        cwd=str(DS_YOLO_DIR), env=env, check=True,
    )
    print(f"  Built: {lib_path}")


def generate_labels():
    """Generate COCO labels.txt for the person model."""
    labels_path = PROJECT_DIR / "pipeline" / "config" / "person_labels.txt"
    # Full COCO 80-class labels (needed since num-detected-classes=80)
    coco_labels = [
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
    labels_path.write_text("\n".join(coco_labels) + "\n")
    print(f"[4/4] Labels written: {labels_path} ({len(coco_labels)} classes)")


def main():
    ENGINE_DIR.mkdir(exist_ok=True)
    print(f"=== Exporting {MODEL_NAME} for DeepStream-Yolo ===\n")

    check_deepstream_yolo()
    pt_path = download_model()
    export_onnx(pt_path)
    build_custom_parser()
    generate_labels()

    print(f"\n=== Export Complete ===")
    print(f"ONNX:   model/engine/{MODEL_NAME}_person.onnx")
    print(f"Config: pipeline/config/infer_person.txt")
    print(f"Parser: DeepStream-Yolo/nvdsinfer_custom_impl_Yolo/libnvdsinfer_custom_impl_Yolo.so")
    print(f"\nTensorRT engine will be built automatically on first pipeline run.")
    print(f"Note: First run takes 10+ minutes for engine generation on Orin Nano.")


if __name__ == "__main__":
    main()
