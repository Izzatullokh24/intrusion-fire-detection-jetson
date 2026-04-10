"""Zone management with polygon point-in-polygon and schedule-based restriction."""

import json
import os
import time
from datetime import datetime, time as dt_time
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import cv2


@dataclass
class Zone:
    id: str
    name: str
    stream_id: int
    polygon: list
    mode: str  # 'always_restricted' | 'scheduled'
    alert_tier: str  # CRITICAL | HIGH | MEDIUM | LOW
    restricted_from: Optional[str] = None  # "HH:MM"
    restricted_until: Optional[str] = None  # "HH:MM"
    _contour: np.ndarray = field(init=False, repr=False)

    def __post_init__(self):
        self._contour = np.array(self.polygon, dtype=np.float32).reshape(-1, 1, 2)

    def is_restricted_now(self) -> bool:
        if self.mode == "always_restricted":
            return True
        if not self.restricted_from or not self.restricted_until:
            return False
        now = datetime.now().time()
        start = dt_time(*map(int, self.restricted_from.split(":")))
        end = dt_time(*map(int, self.restricted_until.split(":")))
        # Handle overnight schedules (e.g., 22:00 -> 06:00)
        if start > end:
            return now >= start or now <= end
        return start <= now <= end

    def contains(self, cx: float, cy: float) -> bool:
        return cv2.pointPolygonTest(self._contour, (cx, cy), False) >= 0


_zones: list[Zone] = []
_zones_mtime: float = 0


def _load_zones(zones_file: str) -> list[Zone]:
    with open(zones_file) as f:
        data = json.load(f)
    zones = []
    for z in data["zones"]:
        schedule = z.get("schedule") or {}
        zones.append(Zone(
            id=z["id"],
            name=z["name"],
            stream_id=z["stream_id"],
            polygon=z["polygon"],
            mode=z["mode"],
            alert_tier=z["alert_tier"],
            restricted_from=schedule.get("restricted_from"),
            restricted_until=schedule.get("restricted_until"),
        ))
    return zones


def get_zones(zones_file: str = "config/zones.json") -> list[Zone]:
    """Hot-reload zones.json if the file has been modified."""
    global _zones, _zones_mtime
    try:
        mtime = os.path.getmtime(zones_file)
    except OSError:
        return _zones
    if mtime > _zones_mtime:
        _zones = _load_zones(zones_file)
        _zones_mtime = mtime
    return _zones


def check_intrusions(stream_id: int, persons: list[dict], zones: list[Zone]) -> list[dict]:
    """Check if any detected persons fall inside restricted zones."""
    events = []
    for zone in zones:
        if zone.stream_id != stream_id:
            continue
        if not zone.is_restricted_now():
            continue
        for person in persons:
            cx = (person["x1"] + person["x2"]) / 2
            cy = (person["y1"] + person["y2"]) / 2
            if zone.contains(cx, cy):
                events.append({
                    "type": "intrusion",
                    "zone_id": zone.id,
                    "zone_name": zone.name,
                    "stream_id": stream_id,
                    "track_id": person.get("track_id"),
                    "confidence": person.get("conf"),
                    "tier": zone.alert_tier,
                    "ts": time.time(),
                })
    return events
