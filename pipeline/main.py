"""Entry point — builds and runs the dual-model DeepStream pipeline."""

import sys
import os
import json
import logging
import argparse

import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst, GLib

import pyds
import paho.mqtt.client as mqtt

from pipeline.probe_handler import osd_sink_pad_probe
import pipeline.probe_handler as probe_mod
from backend.alerts import AlertDispatcher
from backend.snapshot_manager import save_snapshot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

MUXER_BATCH_TIMEOUT_USEC = 40000
MUXER_WIDTH = 1280
MUXER_HEIGHT = 720


def make_element(factory: str, name: str) -> Gst.Element:
    el = Gst.ElementFactory.make(factory, name)
    if not el:
        raise RuntimeError(f"Failed to create GStreamer element: {factory} ({name})")
    return el


def build_source(pipeline: Gst.Pipeline, streammux: Gst.Element,
                 index: int, uri: str):
    """Add an RTSP source and link to streammux."""
    src_bin = Gst.ElementFactory.make("uridecodebin", f"source-bin-{index}")
    if not src_bin:
        raise RuntimeError(f"Failed to create uridecodebin for source {index}")
    src_bin.set_property("uri", uri)

    def on_pad_added(decodebin, pad, idx=index):
        caps = pad.get_current_caps()
        struct = caps.get_structure(0)
        if struct.get_name().startswith("video"):
            sink_pad = streammux.request_pad_simple(f"sink_{idx}")
            if sink_pad and not sink_pad.is_linked():
                pad.link(sink_pad)

    src_bin.connect("pad-added", on_pad_added)
    pipeline.add(src_bin)


def build_pipeline(sources: list[str], config_dir: str = "config") -> Gst.Pipeline:
    num_sources = len(sources)
    pipeline = Gst.Pipeline.new("intrusion-fire-pipeline")

    # --- Streammux ---
    streammux = make_element("nvstreammux", "muxer")
    streammux.set_property("batch-size", num_sources)
    streammux.set_property("width", MUXER_WIDTH)
    streammux.set_property("height", MUXER_HEIGHT)
    streammux.set_property("batched-push-timeout", MUXER_BATCH_TIMEOUT_USEC)
    streammux.set_property("live-source", 1)
    pipeline.add(streammux)

    # --- Sources ---
    for i, uri in enumerate(sources):
        build_source(pipeline, streammux, i, uri)

    # --- Primary GIE (person detection) ---
    pgie = make_element("nvinfer", "primary-gie")
    pgie.set_property("config-file-path", os.path.join(config_dir, "infer_person.txt"))
    pgie.set_property("batch-size", num_sources)
    pipeline.add(pgie)

    # --- Tracker ---
    tracker = make_element("nvtracker", "tracker")
    tracker_config = os.path.join(config_dir, "tracker_bytetrack.yml")
    tracker.set_property("ll-lib-file",
                         "/opt/nvidia/deepstream/deepstream/lib/libnvds_nvmultiobjecttracker.so")
    tracker.set_property("ll-config-file", tracker_config)
    tracker.set_property("tracker-width", 640)
    tracker.set_property("tracker-height", 480)
    pipeline.add(tracker)

    # --- Secondary GIE (fire/smoke detection) ---
    sgie = make_element("nvinfer", "secondary-gie")
    sgie.set_property("config-file-path", os.path.join(config_dir, "infer_fire.txt"))
    sgie.set_property("batch-size", num_sources)
    sgie.set_property("process-mode", 2)  # secondary
    pipeline.add(sgie)

    # --- OSD ---
    nvosd = make_element("nvdsosd", "osd")
    pipeline.add(nvosd)

    # --- Tee for display + RTSP out ---
    tee = make_element("tee", "tee")
    pipeline.add(tee)

    # --- Sink (fakesink for headless, or nvoverlaysink for display) ---
    sink = make_element("fakesink", "sink")
    sink.set_property("sync", 0)
    pipeline.add(sink)

    queue = make_element("queue", "queue-sink")
    pipeline.add(queue)

    # --- Link elements ---
    streammux.link(pgie)
    pgie.link(tracker)
    tracker.link(sgie)
    sgie.link(nvosd)
    nvosd.link(tee)
    tee.link(queue)
    queue.link(sink)

    # --- Attach probe to OSD sink pad ---
    osd_sink_pad = nvosd.get_static_pad("sink")
    if not osd_sink_pad:
        raise RuntimeError("Failed to get OSD sink pad")
    osd_sink_pad.add_probe(Gst.PadProbeType.BUFFER, osd_sink_pad_probe, None)

    return pipeline


def load_sources(config_file: str) -> list[str]:
    """Load RTSP URIs from deepstream_app.txt or fall back to defaults."""
    sources = []
    if os.path.exists(config_file):
        with open(config_file) as f:
            current_section = None
            for line in f:
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    current_section = line[1:-1]
                elif current_section and current_section.startswith("source") and line.startswith("uri="):
                    sources.append(line.split("=", 1)[1])
    if not sources:
        sources = [f"rtsp://localhost:8554/cam{i}" for i in range(4)]
    return sources


def main():
    parser = argparse.ArgumentParser(description="Intrusion + Fire/Smoke Detection Pipeline")
    parser.add_argument("--config-dir", default="pipeline/config",
                        help="Path to config directory")
    parser.add_argument("--mqtt-host", default="localhost", help="MQTT broker host")
    parser.add_argument("--mqtt-port", type=int, default=1883, help="MQTT broker port")
    parser.add_argument("--snapshot-dir", default="snapshots",
                        help="Directory to save alert snapshots")
    args = parser.parse_args()

    Gst.init(None)

    # --- MQTT client ---
    mqtt_cfg = {"host": args.mqtt_host, "port": args.mqtt_port}
    try:
        client = mqtt.Client(client_id="deepstream-pipeline")
        client.connect(mqtt_cfg["host"], mqtt_cfg["port"])
        client.loop_start()
        logger.info("Connected to MQTT broker at %s:%d", mqtt_cfg["host"], mqtt_cfg["port"])
    except Exception as e:
        logger.warning("MQTT connection failed: %s — running without MQTT", e)
        client = None

    # --- Alert dispatcher ---
    alert_config = {
        "mqtt": mqtt_cfg,
        "email": {
            "smtp_host": os.environ.get("SMTP_HOST", ""),
            "smtp_port": int(os.environ.get("SMTP_PORT", "587")),
            "username": os.environ.get("SMTP_USER", ""),
            "password": os.environ.get("SMTP_PASS", ""),
            "to": os.environ.get("ALERT_EMAIL", ""),
        },
        "webhook_url": os.environ.get("ALERT_WEBHOOK_URL", ""),
    }
    dispatcher = AlertDispatcher(alert_config, mqtt_client=client)

    # --- Snapshot callback ---
    os.makedirs(args.snapshot_dir, exist_ok=True)

    def on_snapshot(stream_id, frame_num, event):
        save_snapshot(args.snapshot_dir, stream_id, frame_num, event)

    # --- Wire globals into probe ---
    probe_mod.mqtt_client = client
    probe_mod.alert_dispatcher = dispatcher
    probe_mod.snapshot_callback = on_snapshot

    # --- Build pipeline ---
    sources = load_sources(os.path.join(args.config_dir, "deepstream_app.txt"))
    logger.info("Starting pipeline with %d sources: %s", len(sources), sources)
    pipeline = build_pipeline(sources, config_dir=args.config_dir)

    # --- Run ---
    loop = GLib.MainLoop()
    bus = pipeline.get_bus()
    bus.add_signal_watch()

    def on_message(bus, msg):
        t = msg.type
        if t == Gst.MessageType.EOS:
            logger.info("End of stream")
            loop.quit()
        elif t == Gst.MessageType.ERROR:
            err, debug = msg.parse_error()
            logger.error("Pipeline error: %s\n%s", err, debug)
            loop.quit()
        elif t == Gst.MessageType.WARNING:
            err, debug = msg.parse_warning()
            logger.warning("Pipeline warning: %s\n%s", err, debug)

    bus.connect("message", on_message)

    pipeline.set_state(Gst.State.PLAYING)
    logger.info("Pipeline is PLAYING")

    try:
        loop.run()
    except KeyboardInterrupt:
        logger.info("Interrupted — shutting down")
    finally:
        pipeline.set_state(Gst.State.NULL)
        if client:
            client.loop_stop()
            client.disconnect()
        logger.info("Pipeline stopped")


if __name__ == "__main__":
    main()
