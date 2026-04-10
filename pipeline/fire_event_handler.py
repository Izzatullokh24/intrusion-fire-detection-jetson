"""Fire and smoke event detection handler — always-on, high-priority alerts."""

import time
import json
import logging

logger = logging.getLogger(__name__)

FIRE_CLASS_ID = 0
SMOKE_CLASS_ID = 1

# Cooldown to avoid spamming alerts for the same fire
_last_fire_alert: dict[tuple, float] = {}
FIRE_COOLDOWN_S = 10.0
SMOKE_COOLDOWN_S = 15.0


def process_fire_detections(
    stream_id: int,
    fire_detections: list[dict],
    mqtt_client=None,
    alert_dispatcher=None,
) -> list[dict]:
    """Process fire/smoke detections and publish alerts.

    Args:
        stream_id: Camera stream index
        fire_detections: List of detection dicts with class_id, conf, bbox
        mqtt_client: paho MQTT client (optional)
        alert_dispatcher: AlertDispatcher instance (optional)

    Returns:
        List of fire/smoke event dicts that were published
    """
    now = time.time()
    events = []

    for det in fire_detections:
        class_id = det["class_id"]
        label = "fire" if class_id == FIRE_CLASS_ID else "smoke"
        cooldown = FIRE_COOLDOWN_S if class_id == FIRE_CLASS_ID else SMOKE_COOLDOWN_S

        # Cooldown key: (stream_id, class_id)
        key = (stream_id, class_id)
        if now - _last_fire_alert.get(key, 0) < cooldown:
            continue
        _last_fire_alert[key] = now

        tier = "CRITICAL" if class_id == FIRE_CLASS_ID else "HIGH"
        event = {
            "type": label,
            "stream_id": stream_id,
            "confidence": det["conf"],
            "tier": tier,
            "bbox": {
                "x1": det.get("x1", 0),
                "y1": det.get("y1", 0),
                "x2": det.get("x2", 0),
                "y2": det.get("y2", 0),
            },
            "ts": now,
        }
        events.append(event)

        logger.warning(
            "[%s] %s detected on stream %d (conf=%.2f)",
            tier, label.upper(), stream_id, det["conf"],
        )

        if mqtt_client:
            mqtt_client.publish(
                f"security/fire",
                json.dumps(event),
            )

        if alert_dispatcher:
            alert_dispatcher.dispatch(event)

    return events
