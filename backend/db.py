"""SQLite database for event logging."""

import sqlite3
import json
import time
import threading
from pathlib import Path
from contextlib import contextmanager

DB_PATH = Path(__file__).parent.parent / "data" / "events.db"

_local = threading.local()


def _get_conn() -> sqlite3.Connection:
    if not hasattr(_local, "conn") or _local.conn is None:
        DB_PATH.parent.mkdir(exist_ok=True)
        _local.conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        _local.conn.row_factory = sqlite3.Row
        _local.conn.execute("PRAGMA journal_mode=WAL")
    return _local.conn


def init_db():
    conn = _get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            type TEXT NOT NULL,
            tier TEXT NOT NULL,
            stream_id INTEGER,
            zone_id TEXT,
            zone_name TEXT,
            track_id INTEGER,
            confidence REAL,
            bbox TEXT,
            snapshot_path TEXT,
            extra TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC);
        CREATE INDEX IF NOT EXISTS idx_events_type ON events(type);
        CREATE INDEX IF NOT EXISTS idx_events_tier ON events(tier);

        CREATE TABLE IF NOT EXISTS zones (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            stream_id INTEGER NOT NULL,
            polygon TEXT NOT NULL,
            mode TEXT NOT NULL,
            schedule TEXT,
            alert_tier TEXT NOT NULL,
            updated_at TEXT DEFAULT (datetime('now'))
        );
    """)
    conn.commit()


def insert_event(event: dict) -> int:
    conn = _get_conn()
    bbox = json.dumps(event.get("bbox")) if event.get("bbox") else None
    extra = json.dumps({k: v for k, v in event.items()
                        if k not in ("type", "tier", "stream_id", "zone_id",
                                     "zone_name", "track_id", "confidence",
                                     "bbox", "snapshot_path", "ts")})
    cur = conn.execute(
        """INSERT INTO events (ts, type, tier, stream_id, zone_id, zone_name,
           track_id, confidence, bbox, snapshot_path, extra)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            event.get("ts", time.time()),
            event["type"],
            event.get("tier", "LOW"),
            event.get("stream_id"),
            event.get("zone_id"),
            event.get("zone_name"),
            event.get("track_id"),
            event.get("confidence"),
            bbox,
            event.get("snapshot_path"),
            extra,
        ),
    )
    conn.commit()
    return cur.lastrowid


def get_events(
    limit: int = 100,
    offset: int = 0,
    event_type: str = None,
    tier: str = None,
    stream_id: int = None,
    since_ts: float = None,
) -> list[dict]:
    conn = _get_conn()
    query = "SELECT * FROM events WHERE 1=1"
    params = []

    if event_type:
        query += " AND type = ?"
        params.append(event_type)
    if tier:
        query += " AND tier = ?"
        params.append(tier)
    if stream_id is not None:
        query += " AND stream_id = ?"
        params.append(stream_id)
    if since_ts:
        query += " AND ts >= ?"
        params.append(since_ts)

    query += " ORDER BY ts DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def get_event_counts(since_ts: float = None) -> dict:
    conn = _get_conn()
    query = "SELECT type, tier, COUNT(*) as count FROM events"
    params = []
    if since_ts:
        query += " WHERE ts >= ?"
        params.append(since_ts)
    query += " GROUP BY type, tier"
    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


# --- Zone CRUD ---

def upsert_zone(zone: dict):
    conn = _get_conn()
    conn.execute(
        """INSERT OR REPLACE INTO zones (id, name, stream_id, polygon, mode, schedule, alert_tier)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            zone["id"], zone["name"], zone["stream_id"],
            json.dumps(zone["polygon"]), zone["mode"],
            json.dumps(zone.get("schedule")) if zone.get("schedule") else None,
            zone["alert_tier"],
        ),
    )
    conn.commit()


def get_all_zones() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM zones ORDER BY id").fetchall()
    results = []
    for r in dict(r) if False else [dict(r) for r in rows]:
        r["polygon"] = json.loads(r["polygon"]) if r["polygon"] else []
        r["schedule"] = json.loads(r["schedule"]) if r["schedule"] else None
        results.append(r)
    return results


def delete_zone(zone_id: str) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM zones WHERE id = ?", (zone_id,))
    conn.commit()
    return cur.rowcount > 0
