"""Tests for AQI calculation, server-side corrections, storage, calibration, and API."""

from __future__ import annotations

import math
import time

from fastapi.testclient import TestClient

from aqi_server.app import create_app
from aqi_server.aqi import compute_aqi, iaqi_cn, iaqi_us
from aqi_server.calibrate import calibrate, linear_fit
from aqi_server.config import Calibration, NodeConfig, Settings
from aqi_server.correction import epa2021, process, rh_at_temperature
from aqi_server.mqtt_ingest import NodeStatus, handle_message
from aqi_server.storage import Storage


def test_iaqi_cn_breakpoints():
    assert iaqi_cn("pm25", 0) == 0
    assert iaqi_cn("pm25", 35) == 50
    assert iaqi_cn("pm25", 75) == 100
    assert iaqi_cn("pm25", 115) == 150
    assert iaqi_cn("pm25", 500) == 500
    assert iaqi_cn("pm25", 650) == 500
    assert iaqi_cn("pm10", 50) == 50
    assert iaqi_cn("pm10", 150) == 100


def test_iaqi_us_2024_breakpoints():
    assert iaqi_us("pm25", 0) == 0
    assert iaqi_us("pm25", 9.0) == 50
    assert iaqi_us("pm25", 35.4) == 100
    assert iaqi_us("pm25", 55.4) == 150


def test_compute_aqi_primary_pollutant():
    good = compute_aqi("cn", 20, 30)
    assert good is not None
    assert good["aqi"] == 30
    assert good["level"] == "优"
    assert good["primary"] is None  # HJ 633: only when AQI > 50

    polluted = compute_aqi("cn", 75, 60)
    assert polluted is not None
    assert polluted["aqi"] == 100
    assert polluted["level"] == "良"
    assert polluted["primary"] == "PM2.5"


def test_epa2021_and_rh_recalc():
    # Higher RH reduces overestimated PMS5003 PM2.5
    low_rh = epa2021(40.0, 30.0)
    high_rh = epa2021(40.0, 80.0)
    assert low_rh > high_rh > 0
    assert epa2021(0.0, 50.0) == 0.0

    # If sensor self-heats by +2°C, true RH at lower true T is higher
    rh_true = rh_at_temperature(50.0, t_measured=24.0, t_true=22.0)
    assert 55.0 < rh_true < 58.0


def test_process_pipeline():
    settings = Settings(pm_correction="epa2021")
    node = NodeConfig(
        id="living",
        name="客厅",
        calibration={"temperature": Calibration(a=1.0, b=-1.5)},
    )
    out = process({"pm25": 40.0, "pm25_cf1": 45.0, "pm10": 30.0, "temperature": 25.0, "humidity": 50.0}, node, settings)
    assert math.isclose(out["temperature"], 23.5)
    assert out["humidity"] > 50.0
    assert out["pm25_raw"] == 40.0
    assert out["pm25_correction"] == "epa2021"
    assert out["pm25"] != 40.0
    assert out["pm10"] >= out["pm25"]


def test_storage_mqtt_and_api():
    storage = Storage(":memory:")
    settings = Settings(
        aqi_standard="cn",
        pm_correction="epa2021",
        nodes=[
            NodeConfig(id="living", name="客厅"),
            NodeConfig(id="bedroom", name="卧室"),
            NodeConfig(id="kitchen", name="厨房"),
        ],
    )
    app = create_app(settings, storage=storage, start_background=False)
    status: NodeStatus = app.state.status

    assert handle_message(settings, storage, status, "aqi/living/status", b"online") is False
    assert handle_message(settings, storage, status, "aqi/living/pm25", b"28.5") is True
    assert handle_message(settings, storage, status, "aqi/living/pm25_cf1", b"30.0") is True
    assert handle_message(settings, storage, status, "aqi/living/pm10", b"36.0") is True
    assert handle_message(settings, storage, status, "aqi/living/pm03_count", b"185.0") is True
    assert handle_message(settings, storage, status, "aqi/living/temperature", b"23.4") is True
    assert handle_message(settings, storage, status, "aqi/living/humidity", b"48.0") is True
    # Optional future sensor (HCHO) should flow through seamlessly
    assert handle_message(settings, storage, status, "aqi/living/hcho", b"22.0") is True
    # Invalid payload ignored
    assert handle_message(settings, storage, status, "aqi/living/pm25", b"nan") is False

    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True

    s = client.get("/api/summary").json()
    assert len(s["nodes"]) == 3
    living = s["nodes"][0]
    assert living["id"] == "living"
    assert living["online"] is True
    assert living["aqi_now"] is not None
    assert living["aqi_1h"] is not None
    assert living["current"]["pm03_count"] == 185.0
    assert living["current"]["hcho"] == 22.0
    assert any(c["metric"] == "hcho" and c["ok"] for c in living["compliance"])

    h = client.get("/api/history?metric=pm25&hours=6").json()
    assert h["metric"] == "pm25"
    assert len(h["series"]) == 1

    h03 = client.get("/api/history?metric=pm03_count&hours=6").json()
    assert h03["metric"] == "pm03_count"
    assert len(h03["series"]) == 1

    # Dashboard index served
    idx = client.get("/")
    assert idx.status_code == 200 and "uPlot.iife.min.js" in idx.text


def test_colocation_calibration():
    storage = Storage(":memory:")
    settings = Settings()
    t0 = time.time() - 7200
    rows = []
    for i in range(20):
        ts = t0 + i * 300
        true_pm = 10.0 + i * 5.0
        rows.append((ts, "ref", "pm25", true_pm))
        rows.append((ts, "kitchen", "pm25", (true_pm - 2.0) / 1.25))
    storage.insert_many(rows)

    res = calibrate(settings, storage, t0 - 60, t0 + 7200, ["pm25"], reference="ref", bucket=300)
    assert math.isclose(res["ref"]["pm25"]["a"], 1.0, abs_tol=1e-6)
    assert math.isclose(res["kitchen"]["pm25"]["a"], 1.25, abs_tol=1e-3)
    assert math.isclose(res["kitchen"]["pm25"]["b"], 2.0, abs_tol=1e-2)
    assert res["kitchen"]["pm25"]["r2"] > 0.999

    a, b, r2 = linear_fit([1, 2, 3, 4], [3, 5, 7, 9])
    assert math.isclose(a, 2.0) and math.isclose(b, 1.0) and math.isclose(r2, 1.0)


def test_reconnect_clears_stale_offline_and_unified_http_node():
    from aqi_server.config import EnvStationConfig

    storage = Storage(":memory:")
    settings = Settings(
        aqi_standard="cn",
        pm_correction="epa2021",
        env_station=EnvStationConfig(enabled=True, url="http://127.0.0.1:8765", node_id="bedroom"),
        nodes=[
            NodeConfig(id="living", name="客厅", device="ESP32-C3"),
            NodeConfig(id="bedroom", name="卧室", device="STM32F401"),
        ],
    )
    app = create_app(settings, storage=storage, start_background=False)
    status: NodeStatus = app.state.status

    # Simulate ESP32 going offline via LWT, then reconnecting and sending telemetry
    # without re-sending birth status.
    status.set("living", False)
    status._status["living"]["ts"] = time.time() - 5.0
    assert handle_message(settings, storage, status, "aqi/living/pm25", b"20.0") is True
    assert handle_message(settings, storage, status, "aqi/living/temperature", b"23.0") is True
    assert handle_message(settings, storage, status, "aqi/living/humidity", b"50.0") is True

    client = TestClient(app)

    # Simulate STM32 pushing unified reading via HTTP ingest
    now_ts = time.time()
    resp = client.post(
        "/api/nodes/bedroom/ingest",
        json={
            "timestamp": now_ts,
            "metrics": {"temperature": 21.8, "humidity": 68.5, "pressure": 943.25, "altitude": 510.2},
            "extra": {
                "temp": 21.8,
                "humi": 68.5,
                "pres": 943.25,
                "pres_trend": "rising",
                "pres_delta_hpa": 0.72,
                "altitude_m": 510,
                "altitude_raw_m": 510.2,
                "sea_level_hpa": 1002.3,
                "sea_level_source": "auto",
                "city": "成都",
                "mode": "auto",
                "timestamp": now_ts,
                "online": True,
                "fw_version": 3,
            },
        },
    )
    assert resp.status_code == 200 and resp.json()["ok"] is True

    summary = client.get("/api/summary").json()
    by_id = {n["id"]: n for n in summary["nodes"]}
    assert by_id["living"]["online"] is True
    assert by_id["bedroom"]["online"] is True
    assert by_id["bedroom"]["device"] == "STM32F401"
    assert by_id["bedroom"]["current"]["pressure"] == 943.25
    assert by_id["bedroom"]["extra"]["pres_trend"] == "rising"
    assert by_id["bedroom"]["extra"]["fw_version"] == 3

    # Both rooms appear on unified temperature chart; bedroom appears on pressure chart
    h_temp = client.get("/api/history?metric=temperature&hours=6").json()
    assert {s["id"] for s in h_temp["series"]} == {"living", "bedroom"}
    h_pres = client.get("/api/history?metric=pressure&hours=6").json()
    assert [s["id"] for s in h_pres["series"]] == ["bedroom"]


def test_network_status_multi_expected_ips(monkeypatch):
    from aqi_server import service

    monkeypatch.setattr(service, "local_ipv4_addresses", lambda ttl=10.0: ["192.168.1.20", "192.168.31.190"])
    s_miss = Settings(expected_lan_ips=["192.168.1.190", "192.168.31.190"])
    st_miss = service.network_status(s_miss)
    assert st_miss["lan_ip_ok"] is False
    assert st_miss["missing_lan_ips"] == ["192.168.1.190"]

    monkeypatch.setattr(service, "local_ipv4_addresses", lambda ttl=10.0: ["192.168.1.20", "192.168.1.190", "192.168.31.190"])
    st_ok = service.network_status(s_miss)
    assert st_ok["lan_ip_ok"] is True
    assert st_ok["missing_lan_ips"] == []
