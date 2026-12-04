"""Builds the JSON payloads served to the dashboard."""

from __future__ import annotations

import time
from typing import Dict, List, Optional

from .aqi import compute_aqi, level_for, levels
from .config import Settings
from .correction import process
from .mqtt_ingest import NodeStatus
from .storage import Storage

# GB/T 18883-2022《室内空气质量标准》 – (metric, label, limit, unit, window, averaging key)
INDOOR_LIMITS = [
    ("pm25", "PM2.5", 50.0, "µg/m³", "24h"),
    ("pm10", "PM10", 100.0, "µg/m³", "24h"),
    ("co2", "CO₂", 1000.0, "ppm", "1h"),
    ("hcho", "甲醛", 80.0, "µg/m³", "1h"),
]

DISPLAY_METRICS = ["pm25", "pm10", "pm1", "temperature", "humidity", "hcho", "co2", "voc_index", "nox_index", "rssi"]

HISTORY_METRICS = {"pm25", "pm10", "pm1", "temperature", "humidity", "hcho", "co2", "voc_index", "nox_index", "aqi"}

_NICE_BUCKETS = [60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400]


def _round(v: Optional[float], nd: int = 1) -> Optional[float]:
    return None if v is None else round(float(v), nd)


def ordered_nodes(settings: Settings, storage: Storage, since: float) -> List[str]:
    ids = list(settings.node_ids)
    for n in storage.nodes_seen(since):
        if n not in ids:
            ids.append(n)
    return ids


def build_summary(settings: Settings, storage: Storage, status: NodeStatus, mqtt_connected: bool,
                  now: Optional[float] = None) -> dict:
    now = now or time.time()
    latest = storage.latest(now - 3600)
    avg1h = storage.averages(now - 3600, now)
    avg24h = storage.averages(now - 86400, now)

    nodes = []
    for nid in ordered_nodes(settings, storage, now - 86400):
        cfg = settings.node(nid)
        lat = latest.get(nid, {})
        last_ts = max((ts for ts, _ in lat.values()), default=None)
        st = status.get(nid)
        fresh = last_ts is not None and now - last_ts <= settings.offline_after_seconds
        online = fresh and (st is None or st["online"])

        current = process({m: v for m, (_, v) in lat.items()}, cfg, settings) if fresh else {}
        a1 = process(avg1h.get(nid, {}), cfg, settings)
        a24 = process(avg24h.get(nid, {}), cfg, settings)

        compliance = []
        for metric, label, limit, unit, window in INDOOR_LIMITS:
            src = a24 if window == "24h" else a1
            v = src.get(metric)
            if v is None:
                continue
            compliance.append({"metric": metric, "label": label, "value": _round(v), "limit": limit,
                               "unit": unit, "window": window, "ok": v <= limit})

        aqi_now = compute_aqi(settings.aqi_standard, current.get("pm25"), current.get("pm10")) if fresh else None
        aqi_1h = compute_aqi(settings.aqi_standard, a1.get("pm25"), a1.get("pm10"))
        aqi_24h = compute_aqi(settings.aqi_standard, a24.get("pm25"), a24.get("pm10"))

        nodes.append({
            "id": nid,
            "name": cfg.name,
            "online": online,
            "last_seen": last_ts,
            "current": {m: _round(current.get(m)) for m in DISPLAY_METRICS if current.get(m) is not None},
            "pm25_raw": _round(current.get("pm25_raw")),
            "pm25_correction": current.get("pm25_correction"),
            "aqi_now": aqi_now,
            "aqi_1h": aqi_1h,
            "aqi_24h": aqi_24h,
            "avg_1h": {m: _round(a1.get(m)) for m in ("pm25", "pm10", "co2", "hcho") if a1.get(m) is not None},
            "avg_24h": {m: _round(a24.get(m)) for m in ("pm25", "pm10") if a24.get(m) is not None},
            "compliance": compliance,
        })

    worst = max(
        ((n["aqi_now"] or n["aqi_1h"])["aqi"] for n in nodes if n["online"] and (n["aqi_now"] or n["aqi_1h"])),
        default=None,
    )
    return {
        "title": settings.title,
        "generated_at": now,
        "aqi_standard": settings.aqi_standard,
        "pm_correction": settings.pm_correction,
        "levels": levels(settings.aqi_standard),
        "mqtt_connected": mqtt_connected,
        "house_aqi": None if worst is None else _with_level(settings, worst),
        "nodes": nodes,
    }


def _with_level(settings: Settings, aqi: int) -> dict:
    label, color = level_for(settings.aqi_standard, aqi)
    return {"aqi": aqi, "level": label, "color": color}


def pick_bucket(hours: float) -> int:
    target = hours * 3600 / 360  # ~360 points per series
    for b in _NICE_BUCKETS:
        if b >= target:
            return b
    return _NICE_BUCKETS[-1]


def build_history(settings: Settings, storage: Storage, metric: str, hours: float,
                  now: Optional[float] = None) -> dict:
    if metric not in HISTORY_METRICS:
        raise ValueError(f"unknown metric {metric}")
    now = now or time.time()
    hours = max(0.5, min(hours, 24 * 366))
    start = now - hours * 3600
    bucket = pick_bucket(hours)
    use_hourly = bucket >= 3600 or start < now - settings.raw_retention_days * 86400
    data = storage.bucketed(start, now, bucket, use_hourly=use_hourly)
    if use_hourly:
        bucket = max(3600, bucket // 3600 * 3600)

    xs = sorted({b for node in data.values() for b in node})
    series = []
    for nid in ordered_nodes(settings, storage, start):
        cfg = settings.node(nid)
        buckets = data.get(nid, {})
        values: List[Optional[float]] = []
        for x in xs:
            raw = buckets.get(x)
            if not raw:
                values.append(None)
                continue
            p = process(raw, cfg, settings)
            if metric == "aqi":
                a = compute_aqi(settings.aqi_standard, p.get("pm25"), p.get("pm10"))
                values.append(a["aqi"] if a else None)
            else:
                values.append(_round(p.get(metric)))
        if any(v is not None for v in values):
            series.append({"id": nid, "name": cfg.name, "values": values})
    return {"metric": metric, "hours": hours, "bucket_seconds": bucket, "x": xs, "series": series}
