"""FastAPI backend — REST API + WebSocket for the React dashboard."""

import os
import json
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import paho.mqtt.client as mqtt

from backend import db
from backend.snapshot_manager import list_snapshots

app = FastAPI(title="Intrusion & Fire Detection API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount snapshot images
SNAPSHOT_DIR = os.environ.get("SNAPSHOT_DIR", "snapshots")
snapshot_path = Path(SNAPSHOT_DIR)
snapshot_path.mkdir(exist_ok=True)
app.mount("/snapshots", StaticFiles(directory=str(snapshot_path)), name="snapshots")

# WebSocket clients for live events
ws_clients: set[WebSocket] = set()

# MQTT subscription to forward events to WebSocket clients
mqtt_client = None


def setup_mqtt():
    global mqtt_client
    host = os.environ.get("MQTT_HOST", "localhost")
    port = int(os.environ.get("MQTT_PORT", "1883"))

    def on_connect(client, userdata, flags, rc):
        client.subscribe("security/#")

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
            payload["mqtt_topic"] = msg.topic
            import asyncio
            for ws in list(ws_clients):
                try:
                    asyncio.run(ws.send_json(payload))
                except Exception:
                    ws_clients.discard(ws)
        except Exception:
            pass

    try:
        mqtt_client = mqtt.Client(client_id="fastapi-backend")
        mqtt_client.on_connect = on_connect
        mqtt_client.on_message = on_message
        mqtt_client.connect(host, port)
        mqtt_client.loop_start()
    except Exception:
        mqtt_client = None


@app.on_event("startup")
async def startup():
    db.init_db()
    setup_mqtt()


@app.on_event("shutdown")
async def shutdown():
    if mqtt_client:
        mqtt_client.loop_stop()
        mqtt_client.disconnect()


# --- Events ---

@app.get("/api/events")
async def get_events(
    limit: int = Query(100, le=500),
    offset: int = Query(0, ge=0),
    type: str = Query(None),
    tier: str = Query(None),
    stream_id: int = Query(None),
    since: float = Query(None),
):
    events = db.get_events(
        limit=limit, offset=offset,
        event_type=type, tier=tier,
        stream_id=stream_id, since_ts=since,
    )
    return {"events": events, "count": len(events)}


@app.get("/api/events/stats")
async def get_event_stats(since: float = Query(None)):
    counts = db.get_event_counts(since_ts=since)
    return {"stats": counts}


# --- Zones ---

@app.get("/api/zones")
async def get_zones():
    zones_file = Path("pipeline/config/zones.json")
    if zones_file.exists():
        with open(zones_file) as f:
            data = json.load(f)
        return data
    return {"zones": []}


@app.put("/api/zones")
async def update_zones(zones_data: dict):
    zones_file = Path("pipeline/config/zones.json")
    zones_file.parent.mkdir(parents=True, exist_ok=True)
    with open(zones_file, "w") as f:
        json.dump(zones_data, f, indent=2)
    # Also update DB for zone history
    for zone in zones_data.get("zones", []):
        db.upsert_zone(zone)
    return {"status": "ok", "zones_count": len(zones_data.get("zones", []))}


@app.delete("/api/zones/{zone_id}")
async def delete_zone(zone_id: str):
    # Remove from JSON config
    zones_file = Path("pipeline/config/zones.json")
    if zones_file.exists():
        with open(zones_file) as f:
            data = json.load(f)
        data["zones"] = [z for z in data["zones"] if z["id"] != zone_id]
        with open(zones_file, "w") as f:
            json.dump(data, f, indent=2)
    db.delete_zone(zone_id)
    return {"status": "deleted", "zone_id": zone_id}


# --- Snapshots ---

@app.get("/api/snapshots")
async def get_snapshots(limit: int = Query(50), date: str = Query(None)):
    snaps = list_snapshots(SNAPSHOT_DIR, limit=limit, date=date)
    return {"snapshots": snaps, "count": len(snaps)}


# --- System health ---

@app.get("/api/health")
async def get_health():
    import subprocess
    stats = {"gpu_temp_c": 0, "ram_used_mb": 0, "ram_total_mb": 8192,
             "cpu_str": "N/A", "uptime": "N/A"}
    try:
        result = subprocess.run(
            ["tegrastats", "--interval", "1000"],
            capture_output=True, text=True, timeout=2,
        )
        import re
        line = result.stdout.strip().split("\n")[-1]
        ram = re.search(r"RAM (\d+)/(\d+)MB", line)
        gpu_temp = re.search(r"GPU@(\d+)C", line)
        cpu = re.search(r"CPU \[([^\]]+)\]", line)
        if ram:
            stats["ram_used_mb"] = int(ram.group(1))
            stats["ram_total_mb"] = int(ram.group(2))
        if gpu_temp:
            stats["gpu_temp_c"] = int(gpu_temp.group(1))
        if cpu:
            stats["cpu_str"] = cpu.group(1)
    except Exception:
        pass

    try:
        with open("/proc/uptime") as f:
            uptime_s = float(f.read().split()[0])
            hours = int(uptime_s // 3600)
            mins = int((uptime_s % 3600) // 60)
            stats["uptime"] = f"{hours}h {mins}m"
    except Exception:
        pass

    return stats


# --- WebSocket for live events ---

@app.websocket("/ws/events")
async def ws_events(websocket: WebSocket):
    await websocket.accept()
    ws_clients.add(websocket)
    try:
        while True:
            # Keep connection alive, receive any client messages
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        ws_clients.discard(websocket)
