"""Save alert snapshots to disk for review in the dashboard."""

import os
import time
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def save_snapshot(
    snapshot_dir: str,
    stream_id: int,
    frame_num: int,
    event: dict,
    frame_data: bytes = None,
) -> str:
    """Save event metadata (and optionally frame image) as a snapshot.

    Returns the snapshot file path.
    """
    ts = event.get("ts", time.time())
    timestamp_str = time.strftime("%Y%m%d_%H%M%S", time.localtime(ts))
    event_type = event.get("type", "event")
    tier = event.get("tier", "LOW")

    base_name = f"{timestamp_str}_stream{stream_id}_{event_type}_{tier}"
    snap_dir = Path(snapshot_dir) / time.strftime("%Y-%m-%d", time.localtime(ts))
    snap_dir.mkdir(parents=True, exist_ok=True)

    # Save metadata
    meta_path = snap_dir / f"{base_name}.json"
    meta = {
        "stream_id": stream_id,
        "frame_num": frame_num,
        "event": event,
        "timestamp": timestamp_str,
    }
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2, default=str)

    # Save frame image if provided
    img_path = None
    if frame_data:
        img_path = snap_dir / f"{base_name}.jpg"
        with open(img_path, "wb") as f:
            f.write(frame_data)
        logger.info("Snapshot saved: %s", img_path)
    else:
        logger.info("Snapshot metadata saved: %s", meta_path)

    return str(img_path or meta_path)


def list_snapshots(snapshot_dir: str, limit: int = 50, date: str = None) -> list[dict]:
    """List recent snapshots for the dashboard."""
    snap_path = Path(snapshot_dir)
    if not snap_path.exists():
        return []

    results = []
    date_dirs = sorted(snap_path.iterdir(), reverse=True)

    for date_dir in date_dirs:
        if not date_dir.is_dir():
            continue
        if date and date_dir.name != date:
            continue

        json_files = sorted(date_dir.glob("*.json"), reverse=True)
        for jf in json_files:
            try:
                with open(jf) as f:
                    meta = json.load(f)
                # Check for companion image
                img = jf.with_suffix(".jpg")
                meta["has_image"] = img.exists()
                meta["image_path"] = str(img) if img.exists() else None
                meta["meta_path"] = str(jf)
                results.append(meta)
            except (json.JSONDecodeError, OSError):
                continue

            if len(results) >= limit:
                return results

    return results
