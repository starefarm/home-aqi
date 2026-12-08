"""Builds the JSON payloads served to the dashboard."""

from __future__ import annotations

import re
import subprocess
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from .aqi import compute_aqi, level_for, levels
from .config import Settings
from .correction import process
from .mqtt_ingest import NodeStatus
from .storage import Storage

if TYPE_CHECKING:
    from .env_bridge import EnvStationBridge

# GB/T 18883-2022《室内空气质量标准》 – (metric, label, limit, unit, window, averaging key)
INDOOR_LIMITS = [
    ("pm25", "PM2.5", 50.0, "µg/m³", "24h"),
    ("pm10", "PM10", 100.0, "µg/m³", "24h"),
    ("co2", "CO₂", 1000.0, "ppm", "1h"),
    ("hcho", "甲醛", 80.0, "µg/m³", "1h"),
]

DISPLAY_METRICS = [
    "pm25", "pm10", "pm1", "pm03_count",
    "temperature", "humidity",
    "pressure", "altitude",
    "hcho", "co2", "voc_index", "nox_index", "rssi",
]

HISTORY_METRICS = {
    "pm25", "pm10", "pm1", "pm03_count",
    "temperature", "humidity",
    "pressure", "altitude",
    "hcho", "co2", "voc_index", "nox_index", "aqi",
}

_METRIC_DIGITS = {"pressure": 2, "altitude": 1, "pm03_count": 0}

_NICE_BUCKETS = [60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400]

_IPV4_RE = re.compile(r"\binet\s+(\d{1,3}(?:\.\d{1,3}){3})\b")
_ip_cache_ts: float = 0.0
_ip_cache_vals: List[str] = []


def _round(v: Optional[float], nd: int = 1) -> Optional[float]:
    return None if v is None else round(float(v), nd)


def _metric_round(metric: str, v: Optional[float]) -> Optional[float]:
    return _round(v, _METRIC_DIGITS.get(metric, 1))


def local_ipv4_addresses(ttl: float = 10.0) -> List[str]:
    """Return non-loopback IPv4 addresses bound on this host (cached)."""
    global _ip_cache_ts, _ip_cache_vals
    now = time.time()
    if now - _ip_cache_ts < ttl:
        return list(_ip_cache_vals)
    ips: List[str] = []
    try:
        out = subprocess.check_output(["/sbin/ifconfig"], text=True, timeout=2.0, stderr=subprocess.DEVNULL)
        for m in _IPV4_RE.finditer(out):
            ip = m.group(1)
            if not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    _ip_cache_ts = now
    _ip_cache_vals = ips
    return list(ips)


def network_status(settings: Settings) -> Dict[str, Any]:
    ips = local_ipv4_addresses()
    expected_list = list(settings.expected_lan_ips)
    if settings.expected_lan_ip and settings.expected_lan_ip not in expected_list:
        expected_list.insert(0, settings.expected_lan_ip)
    missing = [ip for ip in expected_list if ip not in ips]
    return {
        "expected_lan_ip": expected_list[0] if expected_list else None,
        "expected_lan_ips": expected_list,
        "missing_lan_ips": missing,
        "local_ips": ips,
        "lan_ip_ok": len(missing) == 0,
    }


def ordered_nodes(settings: Settings, storage: Storage, since: float) -> List[str]:
    ids = list(settings.node_ids)
    for n in storage.nodes_seen(since):
        if n not in ids:
            ids.append(n)
    return ids


def build_summary(
    settings: Settings,
    storage: Storage,
    status: NodeStatus,
    mqtt_connected: bool,
    now: Optional[float] = None,
    env_bridge: Optional["EnvStationBridge"] = None,
) -> dict:
    now = now or time.time()
    latest = storage.latest(now - 3600)
    latest_7d = storage.latest(now - 7 * 86400)
    avg1h = storage.averages(now - 3600, now)
    avg24h = storage.averages(now - 86400, now)

    stm_node_id = env_bridge.node_id if (env_bridge and env_bridge.cfg.enabled) else None
    stm_latest = env_bridge.latest_extra() if (env_bridge and env_bridge.cfg.enabled) else None

    nodes = []
    for nid in ordered_nodes(settings, storage, now - 86400):
        cfg = settings.node(nid)
        lat = latest.get(nid, {})
        lat_any = latest_7d.get(nid, {})
        last_ts = max((ts for ts, _ in lat.values()), default=None)
        if last_ts is None:
            last_ts = max((ts for ts, _ in lat_any.values()), default=None)
        st = status.get(nid)
        fresh = last_ts is not None and now - last_ts <= settings.offline_after_seconds
        # Only treat an LWT "offline" status as authoritative if no newer
        # telemetry has arrived after that offline event (fixes stuck-offline
        # state when a board reconnects without re-emitting birth status).
        will_offline = (
            st is not None
            and not st["online"]
            and (last_ts is None or st["ts"] >= last_ts)
        )
        online = fresh and not will_offline

        current = process({m: v for m, (_, v) in lat.items()}, cfg, settings) if fresh else {}
        last_known_proc = process({m: v for m, (_, v) in lat_any.items()}, cfg, settings) if lat_any else {}
        a1 = process(avg1h.get(nid, {}), cfg, settings)
        a24 = process(avg24h.get(nid, {}), cfg, settings)

        extra: Optional[Dict[str, Any]] = None
        if nid == stm_node_id and stm_latest is not None:
            stm_ts = stm_latest.get("timestamp")
            if stm_ts is not None:
                last_ts = max(last_ts or 0.0, float(stm_ts))
            online = bool(stm_latest.get("online"))
            stm_vals: Dict[str, Optional[float]] = {}
            if stm_latest.get("temp") is not None:
                stm_vals["temperature"] = float(stm_latest["temp"])
            if stm_latest.get("humi") is not None:
                stm_vals["humidity"] = float(stm_latest["humi"])
            if stm_latest.get("pres") is not None:
                stm_vals["pressure"] = float(stm_latest["pres"])
            if stm_latest.get("altitude_m") is not None:
                stm_vals["altitude"] = float(stm_latest["altitude_m"])
            elif stm_latest.get("altitude_raw_m") is not None:
                stm_vals["altitude"] = float(stm_latest["altitude_raw_m"])
            if online:
                current.update(stm_vals)
            last_known_proc.update(stm_vals)
            extra = {
                "kind": "stm32_env",
                "pres_trend": stm_latest.get("pres_trend"),
                "pres_delta_hpa": stm_latest.get("pres_delta_hpa"),
                "altitude_m": stm_latest.get("altitude_m"),
                "altitude_raw_m": stm_latest.get("altitude_raw_m"),
                "sea_level_hpa": stm_latest.get("sea_level_hpa"),
                "sea_level_source": stm_latest.get("sea_level_source"),
                "sea_level_updated": stm_latest.get("sea_level_updated"),
                "mode": stm_latest.get("mode"),
                "city": stm_latest.get("city"),
                "fw_version": stm_latest.get("fw_version"),
                "ota": stm_latest.get("ota"),
                "temp_offset": stm_latest.get("temp_offset"),
                "humi_offset": stm_latest.get("humi_offset"),
            }

        compliance = []
        for metric, label, limit, unit, window in INDOOR_LIMITS:
            src = a24 if window == "24h" else a1
            v = src.get(metric)
            if v is None:
                continue
            compliance.append({"metric": metric, "label": label, "value": _round(v), "limit": limit,
                               "unit": unit, "window": window, "ok": v <= limit})

        aqi_now = compute_aqi(settings.aqi_standard, current.get("pm25"), current.get("pm10")) if (online and fresh) else None
        aqi_1h = compute_aqi(settings.aqi_standard, a1.get("pm25"), a1.get("pm10"))
        aqi_24h = compute_aqi(settings.aqi_standard, a24.get("pm25"), a24.get("pm10"))

        node_payload: Dict[str, Any] = {
            "id": nid,
            "name": cfg.name,
            "device": cfg.device,
            "online": online,
            "last_seen": last_ts,
            "current": {m: _metric_round(m, current.get(m)) for m in DISPLAY_METRICS if current.get(m) is not None},
            "last_known": {m: _metric_round(m, last_known_proc.get(m)) for m in DISPLAY_METRICS if last_known_proc.get(m) is not None},
            "pm25_raw": _round(current.get("pm25_raw")),
            "pm25_correction": current.get("pm25_correction"),
            "aqi_now": aqi_now,
            "aqi_1h": aqi_1h,
            "aqi_24h": aqi_24h,
            "avg_1h": {m: _round(a1.get(m)) for m in ("pm25", "pm10", "co2", "hcho") if a1.get(m) is not None},
            "avg_24h": {m: _round(a24.get(m)) for m in ("pm25", "pm10") if a24.get(m) is not None},
            "compliance": compliance,
        }
        if extra is not None:
            node_payload["extra"] = extra
        nodes.append(node_payload)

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
        "env_station": env_bridge.snapshot() if env_bridge else {"enabled": False, "connected": False},
        "network": network_status(settings),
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
                values.append(_metric_round(metric, p.get(metric)))
        if any(v is not None for v in values):
            series.append({"id": nid, "name": cfg.name, "values": values})
    return {"metric": metric, "hours": hours, "bucket_seconds": bucket, "x": xs, "series": series}
