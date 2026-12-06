"""FastAPI application: JSON API + static dashboard."""

from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Settings
from .env_bridge import EnvStationBridge
from .mqtt_ingest import MqttIngest, NodeStatus
from .service import build_history, build_summary, network_status
from .storage import Storage

log = logging.getLogger(__name__)
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


class Maintenance(threading.Thread):
    """Hourly rollup + raw-data retention, every 10 minutes."""

    def __init__(self, settings: Settings, storage: Storage, interval: int = 600):
        super().__init__(daemon=True, name="aqi-maintenance")
        self.settings, self.storage, self.interval = settings, storage, interval
        self._stop_event = threading.Event()

    def run_once(self) -> None:
        now = time.time()
        self.storage.rollup(now - 2 * 3600)
        removed = self.storage.purge(now - self.settings.raw_retention_days * 86400)
        if removed:
            log.info("purged %d raw rows", removed)

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception:
                log.exception("maintenance failed")
            self._stop_event.wait(self.interval)

    def stop(self) -> None:
        self._stop_event.set()


def create_app(settings: Settings, storage: Optional[Storage] = None, start_background: bool = True) -> FastAPI:
    storage = storage or Storage(settings.db_path)
    status = NodeStatus()
    ingest = MqttIngest(settings, storage, status) if start_background else None
    env_bridge = EnvStationBridge(settings.env_station, storage, status) if settings.env_station.enabled else None
    maintenance = Maintenance(settings, storage) if start_background else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if ingest:
            ingest.start()
        if env_bridge and start_background:
            env_bridge.start()
        if maintenance:
            maintenance.start()
        yield
        if ingest:
            ingest.stop()
        if env_bridge and start_background:
            env_bridge.stop()
        if maintenance:
            maintenance.stop()

    app = FastAPI(title="AQI Home", version=__version__, lifespan=lifespan)
    app.state.settings, app.state.storage, app.state.status = settings, storage, status
    app.state.env_bridge = env_bridge

    @app.get("/api/health")
    def health():
        return {
            "ok": True,
            "version": __version__,
            "mqtt_connected": bool(ingest and ingest.connected),
            "env_station_enabled": bool(env_bridge),
            "env_station_connected": bool(env_bridge and env_bridge.connected),
            "network": network_status(settings),
        }

    @app.get("/api/summary")
    def summary():
        return build_summary(
            settings,
            storage,
            status,
            bool(ingest and ingest.connected),
            env_bridge=env_bridge,
        )

    @app.get("/api/history")
    def history(metric: str = Query("pm25"), hours: float = Query(24.0, gt=0)):
        try:
            return build_history(settings, storage, metric, hours)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/nodes/{node_id}/ingest")
    async def ingest_node(node_id: str, request: Request):
        try:
            payload = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="invalid json")
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="json object required")
        metrics = payload.get("metrics")
        if not isinstance(metrics, dict):
            raise HTTPException(status_code=400, detail="metrics object required")
        ts = payload.get("timestamp")
        extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else None
        if env_bridge and node_id == env_bridge.node_id:
            stored = env_bridge.record_push(metrics, ts=ts, extra=extra)
            return {"ok": True, "stored": stored}
        import math

        sample_ts = float(ts) if isinstance(ts, (int, float)) and math.isfinite(ts) else time.time()
        rows = []
        for k, v in metrics.items():
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if math.isfinite(fv):
                rows.append((sample_ts, node_id, str(k), fv))
        if rows:
            storage.insert_many(rows)
            status.set(node_id, True)
        return {"ok": True, "stored": len(rows)}

    @app.api_route("/api/stm32/{subpath:path}", methods=["GET", "POST"])
    async def proxy_stm32(subpath: str, request: Request):
        if not env_bridge:
            raise HTTPException(status_code=404, detail="stm32 bridge not enabled")
        body = await request.body() if request.method == "POST" else None
        code, raw, ctype = env_bridge.proxy_request(
            request.method,
            subpath,
            query=request.url.query,
            body=body,
            content_type=request.headers.get("content-type"),
        )
        return Response(content=raw, status_code=code, media_type=ctype.split(";")[0])

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
