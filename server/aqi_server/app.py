"""FastAPI application: JSON API + static dashboard."""

from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Settings
from .mqtt_ingest import MqttIngest, NodeStatus
from .service import build_history, build_summary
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
    maintenance = Maintenance(settings, storage) if start_background else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if ingest:
            ingest.start()
        if maintenance:
            maintenance.start()
        yield
        if ingest:
            ingest.stop()
        if maintenance:
            maintenance.stop()

    app = FastAPI(title="AQI Home", version=__version__, lifespan=lifespan)
    app.state.settings, app.state.storage, app.state.status = settings, storage, status

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__, "mqtt_connected": bool(ingest and ingest.connected)}

    @app.get("/api/summary")
    def summary():
        return build_summary(settings, storage, status, bool(ingest and ingest.connected))

    @app.get("/api/history")
    def history(metric: str = Query("pm25"), hours: float = Query(24.0, gt=0)):
        try:
            return build_history(settings, storage, metric, hours)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
