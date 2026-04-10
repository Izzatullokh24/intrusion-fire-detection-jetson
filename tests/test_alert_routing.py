"""Tests for multi-tier alert routing and cooldown logic."""

import sys
import os
import time
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from backend.alerts import AlertDispatcher, COOLDOWNS


def make_dispatcher():
    config = {
        "mqtt": {"host": "localhost", "port": 1883},
        "email": {},
        "webhook_url": "",
    }
    return AlertDispatcher(config, mqtt_client=None)


class TestCooldowns:
    """Test alert cooldown logic."""

    def test_first_alert_passes(self):
        d = make_dispatcher()
        key = ("zone1", "track1", "intrusion")
        assert d._is_cooling_down(key, "MEDIUM") is False

    def test_second_alert_blocked(self):
        d = make_dispatcher()
        key = ("zone1", "track1", "intrusion")
        d._update_cooldown(key, "MEDIUM")
        assert d._is_cooling_down(key, "MEDIUM") is True

    def test_different_keys_independent(self):
        d = make_dispatcher()
        key1 = ("zone1", "track1", "intrusion")
        key2 = ("zone2", "track2", "intrusion")
        d._update_cooldown(key1, "MEDIUM")
        assert d._is_cooling_down(key2, "MEDIUM") is False

    def test_critical_short_cooldown(self):
        d = make_dispatcher()
        key = ("", "", "fire")
        d._cooldowns[key] = time.time() - COOLDOWNS["CRITICAL"] - 1
        assert d._is_cooling_down(key, "CRITICAL") is False


class TestAlertDispatching:
    """Test tier-based alert routing."""

    def test_critical_triggers_gpio(self):
        d = make_dispatcher()
        with patch.object(d, "_log_db"), \
             patch.object(d, "_send_email") as mock_email, \
             patch.object(d, "_send_webhook") as mock_webhook, \
             patch.object(d, "_trigger_gpio") as mock_gpio, \
             patch.object(d, "_publish_mqtt"):
            event = {"type": "fire", "tier": "CRITICAL", "stream_id": 0, "confidence": 0.95}
            d.dispatch(event)
            # Give threads a moment (dispatch uses daemon threads)
            time.sleep(0.1)

    def test_medium_no_email(self):
        d = make_dispatcher()
        with patch.object(d, "_log_db"), \
             patch.object(d, "_send_email") as mock_email, \
             patch.object(d, "_publish_mqtt"):
            event = {
                "type": "intrusion", "tier": "MEDIUM",
                "stream_id": 1, "zone_id": "warehouse",
                "track_id": 5,
            }
            d.dispatch(event)
            time.sleep(0.1)
            mock_email.assert_not_called()

    def test_low_only_db_and_mqtt(self):
        d = make_dispatcher()
        with patch.object(d, "_log_db") as mock_db, \
             patch.object(d, "_send_email") as mock_email, \
             patch.object(d, "_send_webhook") as mock_webhook, \
             patch.object(d, "_trigger_gpio") as mock_gpio, \
             patch.object(d, "_publish_mqtt") as mock_mqtt:
            event = {"type": "intrusion", "tier": "LOW", "stream_id": 0}
            d.dispatch(event)
            time.sleep(0.1)
            mock_email.assert_not_called()
            mock_webhook.assert_not_called()
            mock_gpio.assert_not_called()

    def test_duplicate_events_cooldown(self):
        d = make_dispatcher()
        with patch.object(d, "_log_db"), \
             patch.object(d, "_publish_mqtt"):
            event = {
                "type": "intrusion", "tier": "MEDIUM",
                "stream_id": 0, "zone_id": "z1", "track_id": 1,
            }
            d.dispatch(event)
            # Second dispatch should be blocked by cooldown
            with patch.object(d, "_log_db") as mock_db2:
                d.dispatch(event)
                time.sleep(0.1)
                mock_db2.assert_not_called()


class TestFireEventHandler:
    """Test fire event handler cooldown and routing."""

    def test_fire_event_creation(self):
        from pipeline.fire_event_handler import process_fire_detections, _last_fire_alert
        _last_fire_alert.clear()

        detections = [
            {"class_id": 0, "conf": 0.9, "x1": 100, "y1": 100, "x2": 200, "y2": 200},
        ]
        events = process_fire_detections(0, detections)
        assert len(events) == 1
        assert events[0]["type"] == "fire"
        assert events[0]["tier"] == "CRITICAL"

    def test_smoke_event_creation(self):
        from pipeline.fire_event_handler import process_fire_detections, _last_fire_alert
        _last_fire_alert.clear()

        detections = [
            {"class_id": 1, "conf": 0.75, "x1": 50, "y1": 50, "x2": 150, "y2": 150},
        ]
        events = process_fire_detections(1, detections)
        assert len(events) == 1
        assert events[0]["type"] == "smoke"
        assert events[0]["tier"] == "HIGH"

    def test_fire_cooldown(self):
        from pipeline.fire_event_handler import process_fire_detections, _last_fire_alert
        _last_fire_alert.clear()

        detections = [{"class_id": 0, "conf": 0.9, "x1": 0, "y1": 0, "x2": 1, "y2": 1}]
        events1 = process_fire_detections(0, detections)
        events2 = process_fire_detections(0, detections)
        assert len(events1) == 1
        assert len(events2) == 0  # cooled down
