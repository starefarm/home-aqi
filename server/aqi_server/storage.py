"""SQLite time-series storage.

* ``readings`` – raw values as published by the nodes (kept N days)
* ``hourly``   – hourly aggregates (kept forever, used for long ranges)

Raw values are stored *uncorrected*; calibration is applied at read time so
new calibration coefficients apply retroactively.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    ts     REAL    NOT NULL,
    node   TEXT    NOT NULL,
    metric TEXT    NOT NULL,
    value  REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings (ts);
CREATE INDEX IF NOT EXISTS idx_readings_node_metric_ts ON readings (node, metric, ts);
CREATE TABLE IF NOT EXISTS hourly (
    hour   INTEGER NOT NULL,
    node   TEXT    NOT NULL,
    metric TEXT    NOT NULL,
    avg    REAL    NOT NULL,
    min    REAL    NOT NULL,
    max    REAL    NOT NULL,
    n      INTEGER NOT NULL,
    PRIMARY KEY (hour, node, metric)
);
"""

# node -> bucket_ts -> metric -> value
Buckets = Dict[str, Dict[int, Dict[str, float]]]


class Storage:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            if path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)

    # ------------------------------------------------------------ writes --
    def insert(self, ts: float, node: str, metric: str, value: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO readings (ts, node, metric, value) VALUES (?, ?, ?, ?)",
                (ts, node, metric, value),
            )

    def insert_many(self, rows: Iterable[Tuple[float, str, str, float]]) -> None:
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.executemany("INSERT INTO readings (ts, node, metric, value) VALUES (?, ?, ?, ?)", rows)
            self._conn.execute("COMMIT")

    def rollup(self, since: float) -> None:
        """(Re)compute hourly aggregates for every hour starting at ``since``."""
        start_hour = int(since // 3600 * 3600)
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO hourly (hour, node, metric, avg, min, max, n)
                SELECT CAST(ts / 3600 AS INTEGER) * 3600 AS h, node, metric,
                       AVG(value), MIN(value), MAX(value), COUNT(*)
                FROM readings WHERE ts >= ?
                GROUP BY h, node, metric
                """,
                (start_hour,),
            )

    def purge(self, before: float) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM readings WHERE ts < ?", (before,))
            return cur.rowcount

    # ------------------------------------------------------------- reads --
    def latest(self, since: float) -> Dict[str, Dict[str, Tuple[float, float]]]:
        """Most recent (ts, value) per node/metric newer than ``since``."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT r.node, r.metric, r.ts, r.value FROM readings r
                JOIN (SELECT node, metric, MAX(ts) AS mts FROM readings
                      WHERE ts >= ? GROUP BY node, metric) m
                  ON r.node = m.node AND r.metric = m.metric AND r.ts = m.mts
                """,
                (since,),
            ).fetchall()
        out: Dict[str, Dict[str, Tuple[float, float]]] = defaultdict(dict)
        for node, metric, ts, value in rows:
            out[node][metric] = (ts, value)
        return dict(out)

    def averages(self, start: float, end: float) -> Dict[str, Dict[str, float]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT node, metric, AVG(value) FROM readings WHERE ts >= ? AND ts < ? GROUP BY node, metric",
                (start, end),
            ).fetchall()
        out: Dict[str, Dict[str, float]] = defaultdict(dict)
        for node, metric, avg in rows:
            out[node][metric] = avg
        return dict(out)

    def bucketed(
        self,
        start: float,
        end: float,
        bucket_s: int,
        metrics: Optional[List[str]] = None,
        use_hourly: bool = False,
    ) -> Buckets:
        """Bucket averages per node/metric. ``use_hourly`` reads the rollup table."""
        params: list = []
        metric_clause = ""
        if metrics:
            metric_clause = " AND metric IN (%s)" % ",".join("?" * len(metrics))
        if use_hourly:
            bucket_s = max(3600, bucket_s // 3600 * 3600)
            sql = (
                "SELECT node, metric, CAST(hour / ? AS INTEGER) * ? AS b, SUM(avg * n) / SUM(n) "
                "FROM hourly WHERE hour >= ? AND hour < ?" + metric_clause + " GROUP BY node, metric, b"
            )
        else:
            sql = (
                "SELECT node, metric, CAST(ts / ? AS INTEGER) * ? AS b, AVG(value) "
                "FROM readings WHERE ts >= ? AND ts < ?" + metric_clause + " GROUP BY node, metric, b"
            )
        params = [bucket_s, bucket_s, start, end] + list(metrics or [])
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out: Buckets = defaultdict(lambda: defaultdict(dict))
        for node, metric, b, avg in rows:
            out[node][int(b)][metric] = avg
        return {n: dict(v) for n, v in out.items()}

    def nodes_seen(self, since: float = 0) -> List[str]:
        with self._lock:
            rows = self._conn.execute("SELECT DISTINCT node FROM readings WHERE ts >= ?", (since,)).fetchall()
        return sorted(r[0] for r in rows)

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def now() -> float:
    return time.time()
