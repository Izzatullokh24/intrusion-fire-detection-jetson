"""Multi-tier alert dispatcher with cooldown, email, webhook, GPIO, and MQTT."""

import json
import time
import logging
import threading
import requests
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

logger = logging.getLogger(__name__)

COOLDOWNS = {"CRITICAL": 10, "HIGH": 30, "MEDIUM": 120, "LOW": 300}


class AlertDispatcher:
    def __init__(self, config: dict, mqtt_client=None):
        self.cfg = config
        self.mqtt = mqtt_client
        self._cooldowns: dict[tuple, float] = {}
        self._lock = threading.Lock()

    def dispatch(self, event: dict):
        tier = event.get("tier", "LOW")
        key = (event.get("zone_id", ""), event.get("track_id", ""),
               event.get("type", ""))

        with self._lock:
            if self._is_cooling_down(key, tier):
                return
            self._update_cooldown(key, tier)

        # Always log to DB
        threading.Thread(target=self._log_db, args=(event,), daemon=True).start()

        # CRITICAL: webhook + email + GPIO
        # HIGH: webhook + email + MQTT
        # MEDIUM: email + MQTT + snapshot
        # LOW: DB log + MQTT
        if tier in ("CRITICAL", "HIGH"):
            threading.Thread(target=self._send_email, args=(event,), daemon=True).start()
            threading.Thread(target=self._send_webhook, args=(event,), daemon=True).start()
            if tier == "CRITICAL":
                threading.Thread(target=self._trigger_gpio, daemon=True).start()

        if tier in ("CRITICAL", "HIGH", "MEDIUM"):
            self._publish_mqtt(event)

    def _is_cooling_down(self, key: tuple, tier: str) -> bool:
        cooldown = COOLDOWNS.get(tier, 300)
        return time.time() - self._cooldowns.get(key, 0) < cooldown

    def _update_cooldown(self, key: tuple, tier: str):
        self._cooldowns[key] = time.time()

    def _log_db(self, event: dict):
        try:
            from backend.db import insert_event
            insert_event(event)
        except Exception as e:
            logger.error("Failed to log event to DB: %s", e)

    def _send_email(self, event: dict):
        email_cfg = self.cfg.get("email", {})
        if not email_cfg.get("smtp_host") or not email_cfg.get("to"):
            logger.debug("Email not configured, skipping")
            return
        try:
            tier = event.get("tier", "LOW")
            event_type = event.get("type", "unknown")
            subject = f"[{tier}] Security Alert: {event_type.upper()}"

            msg = MIMEMultipart()
            msg["From"] = email_cfg.get("username", "alerts@security.local")
            msg["To"] = email_cfg["to"]
            msg["Subject"] = subject

            body = (
                f"Security Alert\n"
                f"{'=' * 40}\n"
                f"Type: {event_type}\n"
                f"Tier: {tier}\n"
                f"Stream: {event.get('stream_id', 'N/A')}\n"
                f"Zone: {event.get('zone_name', 'N/A')}\n"
                f"Confidence: {event.get('confidence', 'N/A')}\n"
                f"Time: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(event.get('ts', time.time())))}\n"
            )
            msg.attach(MIMEText(body, "plain"))

            with smtplib.SMTP(email_cfg["smtp_host"], email_cfg.get("smtp_port", 587)) as server:
                server.starttls()
                if email_cfg.get("username") and email_cfg.get("password"):
                    server.login(email_cfg["username"], email_cfg["password"])
                server.send_message(msg)

            logger.info("Email alert sent for %s event", event_type)
        except Exception as e:
            logger.error("Email alert failed: %s", e)

    def _send_webhook(self, event: dict):
        url = self.cfg.get("webhook_url")
        if not url:
            return
        try:
            payload = {
                "text": f"🚨 [{event.get('tier')}] {event.get('type', '').upper()} detected on stream {event.get('stream_id')}",
                "event": event,
            }
            resp = requests.post(url, json=payload, timeout=5)
            resp.raise_for_status()
            logger.info("Webhook sent for %s event", event.get("type"))
        except Exception as e:
            logger.error("Webhook failed: %s", e)

    def _trigger_gpio(self):
        try:
            import Jetson.GPIO as GPIO
            ALARM_PIN = 18  # Physical pin 18
            GPIO.setwarnings(False)
            GPIO.setmode(GPIO.BOARD)
            GPIO.setup(ALARM_PIN, GPIO.OUT, initial=GPIO.LOW)
            GPIO.output(ALARM_PIN, GPIO.HIGH)
            time.sleep(3)
            GPIO.output(ALARM_PIN, GPIO.LOW)
            logger.info("GPIO alarm triggered (pin %d, 3s)", ALARM_PIN)
        except ImportError:
            logger.debug("Jetson.GPIO not available — skipping GPIO alarm")
        except Exception as e:
            logger.error("GPIO alarm failed: %s", e)

    def _publish_mqtt(self, event: dict):
        if not self.mqtt:
            return
        try:
            topic = f"security/{event.get('type', 'event')}"
            self.mqtt.publish(topic, json.dumps(event))
        except Exception as e:
            logger.error("MQTT publish failed: %s", e)
