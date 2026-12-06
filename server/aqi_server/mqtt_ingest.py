"""MQTT ingestion.

Topic layout (set by the ESPHome firmware in ``firmware/``)::

    <prefix>/<node_id>/<metric>   numeric payload, e.g. aqi/living/pm25 -> "12"
    <prefix>/<node_id>/status     "online" / "offline" (birth / last-will)
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Dict, Optional

import paho.mqtt.client as mqtt

from .config import Settings
from .storage import Storage

log = logging.getLogger(__name__)

IGNORED_METRICS = {"debug"}


class NodeStatus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._status: Dict[str, dict] = {}

    def set(self, node: str, online: bool) -> None:
        with self._lock:
            self._status[node] = {"online": online, "ts": time.time()}

    def get(self, node: str) -> Optional[dict]:
        with self._lock:
            return self._status.get(node)


def handle_message(settings: Settings, storage: Storage, status: NodeStatus, topic: str, payload: bytes) -> bool:
    """Parse one MQTT message. Returns True if a reading was stored."""
    parts = topic.split("/")
    prefix_parts = settings.topic_prefix.strip("/").split("/")
    if len(parts) != len(prefix_parts) + 2 or parts[: len(prefix_parts)] != prefix_parts:
        return False
    node, metric = parts[-2], parts[-1]
    text = payload.decode("utf-8", errors="replace").strip()
    if metric == "status":
        status.set(node, text.lower() == "online")
        return False
    if metric in IGNORED_METRICS:
        return False
    try:
        value = float(text)
    except ValueError:
        return False
    if not math.isfinite(value):
        return False
    storage.insert(time.time(), node, metric, value)
    return True


class MqttIngest:
    def __init__(self, settings: Settings, storage: Storage, status: NodeStatus):
        self.settings = settings
        self.storage = storage
        self.status = status
        self.connected = False
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="aqi-server")
        if settings.mqtt_username:
            self.client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
        self.client.on_connect = self._on_connect
        self.client.on_connect_fail = self._on_connect_fail
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=15)

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            log.warning("MQTT connect failed: %s", reason_code)
            return
        self.connected = True
        topic = f"{self.settings.topic_prefix.strip('/')}/+/+"
        client.subscribe(topic)
        log.info("MQTT connected to %s:%s, subscribed %s", self.settings.mqtt_host, self.settings.mqtt_port, topic)

    def _on_connect_fail(self, client, userdata):
        self.connected = False
        log.warning("MQTT connect attempt to %s:%s failed; will retry", self.settings.mqtt_host, self.settings.mqtt_port)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = False
        log.warning("MQTT disconnected: %s", reason_code)

    def _on_message(self, client, userdata, msg):
        try:
            handle_message(self.settings, self.storage, self.status, msg.topic, msg.payload)
        except Exception:  # never let one bad message kill the loop
            log.exception("failed to handle %s", msg.topic)

    def start(self) -> None:
        self.client.connect_async(self.settings.mqtt_host, self.settings.mqtt_port, keepalive=60)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()
