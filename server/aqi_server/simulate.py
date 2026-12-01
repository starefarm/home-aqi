"""Fake data for developing the dashboard without hardware.

* ``live``     – publish to MQTT like real ESPHome nodes
* ``backfill`` – write N hours of history straight into the database
"""

from __future__ import annotations

import math
import random
import time
from typing import Dict, List

from .config import Settings

DEFAULT_NODES = ["living", "bedroom", "kitchen"]


class FakeNode:
    def __init__(self, node_id: str, seed: int):
        self.id = node_id
        self.rng = random.Random(seed)
        self.gain = 0.85 + 0.3 * self.rng.random()  # unit-to-unit spread
        self.temp_bias = self.rng.uniform(0.5, 2.0)  # self heating

    def sample(self, ts: float) -> Dict[str, float]:
        hour = (time.localtime(ts).tm_hour + time.localtime(ts).tm_min / 60.0)
        base = 18 + 10 * math.sin((hour - 8) / 24 * 2 * math.pi)  # diurnal outdoor infiltration
        spike = 0.0
        if self.id == "kitchen":
            for meal in (7.5, 12.0, 18.5):  # cooking
                d = hour - meal
                if 0 <= d < 1.0:
                    spike += 180 * math.exp(-d * 4)
        if self.id == "bedroom" and (hour >= 22 or hour < 7):
            base *= 0.6
        pm25 = max(0.0, (base + spike) * self.gain + self.rng.gauss(0, 1.5))
        temp = 21 + 2 * math.sin((hour - 14) / 24 * 2 * math.pi) + self.temp_bias + self.rng.gauss(0, 0.05)
        rh = 45 + 8 * math.sin((hour - 4) / 24 * 2 * math.pi) + (15 * spike / 180 if spike else 0)
        return {
            "pm25": round(pm25),
            "pm25_cf1": round(pm25 * (1.0 if pm25 < 30 else 1.25)),
            "pm1": round(pm25 * 0.7),
            "pm10": round(pm25 * 1.3 + self.rng.gauss(0, 1)),
            "pm03_count": round(pm25 * 180 + self.rng.gauss(0, 30)),
            "temperature": round(temp, 2),
            "humidity": round(min(99, max(5, rh + self.rng.gauss(0, 0.3))), 1),
            "rssi": round(-55 - 10 * self.rng.random()),
        }


def backfill(settings: Settings, hours: float, nodes: List[str], step: int = 60) -> int:
    from .storage import Storage

    storage = Storage(settings.db_path)
    fakes = [FakeNode(n, i) for i, n in enumerate(nodes)]
    now = time.time()
    rows = []
    t = now - hours * 3600
    while t < now:
        for f in fakes:
            for m, v in f.sample(t).items():
                rows.append((t, f.id, m, float(v)))
        t += step
    storage.insert_many(rows)
    storage.rollup(now - hours * 3600)
    print(f"backfilled {len(rows)} rows into {settings.db_path}")
    return 0


def live(settings: Settings, nodes: List[str], interval: float = 5.0) -> int:
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="aqi-simulator")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
    client.connect(settings.mqtt_host, settings.mqtt_port)
    client.loop_start()
    prefix = settings.topic_prefix.strip("/")
    fakes = [FakeNode(n, i) for i, n in enumerate(nodes)]
    for f in fakes:
        client.publish(f"{prefix}/{f.id}/status", "online", retain=True)
    print(f"publishing fake data for {nodes} to {settings.mqtt_host}:{settings.mqtt_port} every {interval}s (Ctrl-C to stop)")
    try:
        while True:
            for f in fakes:
                for m, v in f.sample(time.time()).items():
                    client.publish(f"{prefix}/{f.id}/{m}", str(v))
            time.sleep(interval)
    except KeyboardInterrupt:
        pass
    finally:
        for f in fakes:
            client.publish(f"{prefix}/{f.id}/status", "offline", retain=True)
        client.loop_stop()
        client.disconnect()
    return 0
