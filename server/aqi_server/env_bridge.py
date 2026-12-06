"""Bridge to an external HTTP environment station (e.g. STM32 EnvDashboard).

Provides:
- Periodic polling + automatic reconnect when the external service restarts or
  comes up later during system boot.
- Automatic history backfill on connect/reconnect so charts stay continuous.
- Instant push ingestion (called by ``POST /api/nodes/{node_id}/ingest``).
- Safe HTTP proxy helpers for barometer calibration and Wi-Fi OTA endpoints.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .config import EnvStationConfig
from .mqtt_ingest import NodeStatus
from .storage import Storage

log = logging.getLogger(__name__)

ALLOWED_PROXY_PATHS = {
    "latest",
    "config",
    "calibrate",
    "location",
    "ota/status",
    "ota/upload",
    "ota/clear",
    "health",
}


def _finite(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


class EnvStationBridge(threading.Thread):
    """Polls an external STM32 EnvDashboard HTTP backend and merges into Storage."""

    def __init__(self, cfg: EnvStationConfig, storage: Storage, status: NodeStatus):
        super().__init__(daemon=True, name="env-station-bridge")
        self.cfg = cfg
        self.storage = storage
        self.status = status
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._connected = False
        self._latest: Optional[Dict[str, Any]] = None
        self._last_error: Optional[str] = None
        self._last_sync_ts: Optional[float] = None
        self._last_sample_ts: float = self._load_last_ts()
        self._needs_backfill = True

    @property
    def node_id(self) -> str:
        return self.cfg.node_id

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._connected

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.cfg.enabled,
                "connected": self._connected,
                "node_id": self.cfg.node_id,
                "last_sync_ts": self._last_sync_ts,
                "last_error": self._last_error,
                "latest": dict(self._latest) if self._latest else None,
            }

    def latest_extra(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return dict(self._latest) if self._latest else None

    def _load_last_ts(self) -> float:
        lat = self.storage.latest(0).get(self.cfg.node_id, {})
        return max((ts for ts, _ in lat.values()), default=0.0)

    def _get_json(self, path: str) -> Dict[str, Any]:
        url = f"{self.cfg.url}{path}"
        req = urllib.request.Request(url, headers={"Accept": "application/json", "Cache-Control": "no-store"})
        with urllib.request.urlopen(req, timeout=self.cfg.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _store_sample(self, ts: float, temp: Optional[float], humi: Optional[float],
                      pres: Optional[float], alt: Optional[float]) -> bool:
        rows: List[Tuple[float, str, str, float]] = []
        nid = self.cfg.node_id
        if temp is not None:
            rows.append((ts, nid, "temperature", temp))
        if humi is not None:
            rows.append((ts, nid, "humidity", humi))
        if pres is not None:
            rows.append((ts, nid, "pressure", pres))
        if alt is not None:
            rows.append((ts, nid, "altitude", alt))
        if not rows:
            return False
        self.storage.insert_many(rows)
        return True

    def record_push(self, metrics: Dict[str, Any], ts: Optional[float] = None,
                    extra: Optional[Dict[str, Any]] = None) -> int:
        """Accept an immediate HTTP push from the STM32 backend."""
        sample_ts = _finite(ts) or time.time()
        rows: List[Tuple[float, str, str, float]] = []
        nid = self.cfg.node_id
        for k, v in metrics.items():
            fv = _finite(v)
            if fv is not None:
                rows.append((sample_ts, nid, str(k), fv))
        with self._lock:
            if sample_ts <= self._last_sample_ts + 0.05:
                # Duplicate of a reading already polled/stored; still refresh metadata.
                if extra:
                    self._latest = dict(extra)
                self._connected = True
                self._last_sync_ts = time.time()
                self._last_error = None
                return 0
            if rows:
                self.storage.insert_many(rows)
                self._last_sample_ts = sample_ts
            if extra:
                self._latest = dict(extra)
            self._connected = True
            self._last_sync_ts = time.time()
            self._last_error = None
        self.status.set(nid, True)
        return len(rows)

    def _backfill_history(self) -> None:
        try:
            payload = self._get_json("/api/history?minutes=1440")
        except Exception as exc:
            log.debug("env-station history backfill skipped: %s", exc)
            return
        items = payload.get("data") or []
        if not items:
            return
        with self._lock:
            cutoff = self._last_sample_ts
        rows: List[Tuple[float, str, str, float]] = []
        nid = self.cfg.node_id
        newest = cutoff
        for item in items:
            ts = _finite(item.get("t"))
            if ts is None or ts <= cutoff + 0.05:
                continue
            t = _finite(item.get("temp"))
            h = _finite(item.get("humi"))
            p = _finite(item.get("pres"))
            a = _finite(item.get("alt"))
            if t is not None:
                rows.append((ts, nid, "temperature", t))
            if h is not None:
                rows.append((ts, nid, "humidity", h))
            if p is not None:
                rows.append((ts, nid, "pressure", p))
            if a is not None:
                rows.append((ts, nid, "altitude", a))
            if ts > newest:
                newest = ts
        if rows:
            self.storage.insert_many(rows)
            with self._lock:
                self._last_sample_ts = max(self._last_sample_ts, newest)
            log.info("env-station backfilled %d points for node '%s'", len(rows), nid)

    def poll_once(self) -> bool:
        """Fetch latest state from the STM32 backend once. Returns True on success."""
        try:
            data = self._get_json("/api/latest")
        except Exception as exc:
            with self._lock:
                was_connected = self._connected
                self._connected = False
                self._last_error = str(exc)
                self._needs_backfill = True
            if was_connected:
                log.warning("env-station disconnected (%s): %s", self.cfg.url, exc)
            return False

        was_disconnected = False
        need_backfill = False
        with self._lock:
            was_disconnected = not self._connected
            self._connected = True
            self._last_error = None
            self._last_sync_ts = time.time()
            self._latest = data
            need_backfill = self._needs_backfill
            self._needs_backfill = False

        if was_disconnected:
            log.info("env-station connected (%s -> node '%s')", self.cfg.url, self.cfg.node_id)

        if need_backfill:
            self._backfill_history()

        ts = _finite(data.get("timestamp"))
        online = bool(data.get("online"))
        if ts is not None:
            with self._lock:
                is_new = ts > self._last_sample_ts + 0.05
            if is_new:
                stored = self._store_sample(
                    ts,
                    _finite(data.get("temp")),
                    _finite(data.get("humi")),
                    _finite(data.get("pres")),
                    _finite(data.get("altitude_raw_m")) if data.get("altitude_raw_m") is not None else _finite(data.get("altitude_m")),
                )
                if stored:
                    with self._lock:
                        self._last_sample_ts = max(self._last_sample_ts, ts)
        self.status.set(self.cfg.node_id, online)
        return True

    def proxy_request(
        self,
        method: str,
        subpath: str,
        query: str = "",
        body: Optional[bytes] = None,
        content_type: Optional[str] = None,
    ) -> Tuple[int, bytes, str]:
        """Forward a whitelisted API call to the local STM32 backend."""
        clean = subpath.strip("/")
        if clean not in ALLOWED_PROXY_PATHS:
            return 404, json.dumps({"ok": False, "error": "unsupported stm32 endpoint"}).encode("utf-8"), "application/json"
        url = f"{self.cfg.url}/api/{clean}"
        if query:
            url = f"{url}?{query}"
        headers: Dict[str, str] = {}
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=body if method == "POST" else None, headers=headers, method=method)
        timeout = 15.0 if clean in ("location", "calibrate", "ota/upload") else self.cfg.timeout
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                ctype = resp.headers.get("Content-Type", "application/json")
                raw = resp.read()
                if method == "POST":
                    # Refresh cached snapshot right away after calibration / OTA change.
                    threading.Thread(target=self.poll_once, daemon=True).start()
                return resp.status, raw, ctype
        except urllib.error.HTTPError as exc:
            raw = exc.read() if exc.fp else b""
            ctype = exc.headers.get("Content-Type", "application/json") if exc.headers else "application/json"
            return exc.code, raw, ctype
        except Exception as exc:
            err = json.dumps({"ok": False, "error": f"STM32 后端未连接: {exc}"}).encode("utf-8")
            return 502, err, "application/json"

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception:
                log.exception("env-station poll error")
            self._stop_event.wait(max(1.0, self.cfg.poll_interval))

    def stop(self) -> None:
        self._stop_event.set()
