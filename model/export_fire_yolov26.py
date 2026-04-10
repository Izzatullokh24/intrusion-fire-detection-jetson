"""Export YOLOv26s fire+smoke detection model to ONNX via DeepStream-Yolo.

Fine-tune on D-Fire dataset, then export ONNX for DeepStream.

Usage:
    # Fine-tune + export
    python3 model/export_fire_yolov26.py --train --data /path/to/dfire.yaml

    # Export existing weights only
    python3 model/export_fire_yolov26.py --weights model/engine/fire_yolov26s_best.pt

Prerequisites:
    pip3 install ultralytics onnx onnxsim onnxruntime
    git clone https://github.com/marcoslucianops/DeepStream-Yolo.git
    Download D-Fire dataset: https://github.com/gaiasd/DFireDataset
"""

import argparse
import os
import sys
import subprocess
import shutil
from pathlib import Path

PROJECT_DIR = Path(__file__).parent.parent
DS_YOLO_DIR = PROJECT_DIR / "DeepStream-Yolo"
ENGINE_DIR = Path(__file__).parent / "engine"
EXPORT_SIZE = 640


def check_deepstream_yolo():
    if not DS_YOLO_DIR.exists():
        print(f"[Setup] Cloning DeepStream-Yolo...")
        subprocess.run(
            ["git", "clone", "https://github.com/marcoslucianops/DeepStream-Yolo.git",
             str(DS_YOLO_DIR)],
            check=True,
        )


def train_fire_model(data_yaml: str, epochs: int = 50) -> Path:
    """Fine-tune YOLOv26s on fire/smoke dataset."""
    from ultralytics import YOLO

    print(f"[Train] Fine-tuning YOLOv26s on {data_yaml} for {epochs} epochs...")
    model = YOLO("yolov26s.pt")
    results = model.train(
        data=data_yaml,
        epochs=epochs,
        imgsz=EXPORT_SIZE,
        batch=8,
        device=0,
        project="runs/fire",
        name="yolov26s_fire",
        patience=15,
        amp=True,
    )
    best_path = Path(results.save_dir) / "weights" / "best.pt"
    print(f"[Train] Best weights: {best_path}")

    # Copy to engine dir
    dst = ENGINE_DIR / "fire_yolov26s_best.pt"
    shutil.copy(str(best_path), str(dst))
    return dst


def export_onnx(weights_path: str) -> Path:
    """Export to ONNX using DeepStream-Yolo compatible format."""
    onnx_path = ENGINE_DIR / "fire_smoke_yolov26s.onnx"

    print(f"[Export] Exporting fire model to ONNX for DeepStream...")

    export_script = DS_YOLO_DIR / "utils" / "export_yoloV8.py"
    if export_script.exists():
        print(f"  Using DeepStream-Yolo export script...")
        subprocess.run(
            [sys.executable, str(export_script),
             "-w", weights_path,
             "-s", str(EXPORT_SIZE),
             "--dynamic"],
            cwd=str(DS_YOLO_DIR),
            check=True,
        )
        generated = list(DS_YOLO_DIR.glob("*.onnx"))
        if generated:
            shutil.move(str(generated[0]), str(onnx_path))
    else:
        print(f"  Using ultralytics export...")
        from ultralytics import YOLO
        model = YOLO(weights_path)
        model.export(
            format="onnx",
            imgsz=EXPORT_SIZE,
            simplify=True,
            opset=16,
            dynamic=True,
        )
        default_onnx = Path(weights_path).with_suffix(".onnx")
        if default_onnx.exists():
            shutil.move(str(default_onnx), str(onnx_path))

    if onnx_path.exists():
        print(f"  ONNX exported: {onnx_path} ({onnx_path.stat().st_size / 1e6:.1f} MB)")
    else:
        print("  ERROR: ONNX export failed!")
        sys.exit(1)

    return onnx_path


def build_custom_parser():
    """Build DeepStream-Yolo custom parser (shared with person model)."""
    lib_path = DS_YOLO_DIR / "nvdsinfer_custom_impl_Yolo" / "libnvdsinfer_custom_impl_Yolo.so"
    if lib_path.exists():
        print(f"[Build] Custom parser already built")
        return

    print(f"[Build] Building DeepStream-Yolo custom parser...")
    cuda_ver = "12.6"
    try:
        result = subprocess.run(["nvcc", "--version"], capture_output=True, text=True)
        for line in result.stdout.split("\n"):
            if "release" in line:
                cuda_ver = line.split("release")[1].strip().split(",")[0].strip()
                break
    except Exception:
        pass

    env = os.environ.copy()
    env["CUDA_VER"] = cuda_ver
    subprocess.run(["make", "-C", "nvdsinfer_custom_impl_Yolo", "clean"],
                    cwd=str(DS_YOLO_DIR), env=env)
    subprocess.run(["make", "-C", "nvdsinfer_custom_impl_Yolo"],
                    cwd=str(DS_YOLO_DIR), env=env, check=True)


def create_dfire_yaml(dataset_dir: str) -> str:
    """Create D-Fire dataset YAML config."""
    yaml_path = Path(dataset_dir) / "dfire.yaml"
    yaml_content = f"""path: {dataset_dir}
train: images/train
val: images/val

names:
  0: fire
  1: smoke"""
    yaml_path.write_text(yaml_content)
    print(f"  Created dataset config: {yaml_path}")
    return str(yaml_path)


def main():
    parser = argparse.ArgumentParser(description="Export YOLOv26s fire+smoke model for DeepStream")
    parser.add_argument("--train", action="store_true", help="Fine-tune on dataset first")
    parser.add_argument("--data", type=str, help="Path to dataset YAML or D-Fire directory")
    parser.add_argument("--weights", type=str, help="Path to existing .pt weights")
    parser.add_argument("--epochs", type=int, default=50)
    args = parser.parse_args()

    ENGINE_DIR.mkdir(exist_ok=True)
    check_deepstream_yolo()

    if args.train:
        if not args.data:
            print("Error: --data required when --train is set")
            return
        data_yaml = args.data
        if not data_yaml.endswith(".yaml"):
            data_yaml = create_dfire_yaml(data_yaml)
        weights = train_fire_model(data_yaml, epochs=args.epochs)
        export_onnx(str(weights))
        build_custom_parser()
    elif args.weights:
        export_onnx(args.weights)
        build_custom_parser()
    else:
        print("=== YOLOv26s Fire/Smoke Model Export (DeepStream-Yolo) ===")
        print()
        print("Usage:")
        print("  Fine-tune + export:")
        print("    python3 model/export_fire_yolov26.py --train --data /path/to/dfire.yaml")
        print()
        print("  Export existing weights:")
        print("    python3 model/export_fire_yolov26.py --weights fire_best.pt")
        print()
        print("Dataset: https://github.com/gaiasd/DFireDataset")

    print("\nTensorRT engine will be auto-generated on first DeepStream pipeline run.")


if __name__ == "__main__":
    main()
