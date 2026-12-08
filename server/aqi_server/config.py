"""Configuration loading (YAML -> dataclasses)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import yaml


@dataclass
class Calibration:
    a: float = 1.0
    b: float = 0.0


@dataclass
class NodeConfig:
    id: str
    name: str
    device: Optional[str] = None
    calibration: Dict[str, Calibration] = field(default_factory=dict)


@dataclass
class EnvStationConfig:
    enabled: bool = False
    url: str = "http://127.0.0.1:8765"
    node_id: str = "bedroom"
    poll_interval: float = 5.0
    timeout: float = 3.0


@dataclass
class Settings:
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_username: Optional[str] = None
    mqtt_password: Optional[str] = None
    topic_prefix: str = "aqi"
    http_host: str = "0.0.0.0"
    http_port: int = 8080
    db_path: str = "data/aqi.db"
    raw_retention_days: int = 30
    aqi_standard: str = "cn"  # cn | us
    pm_correction: str = "epa2021"  # none | epa2021
    offline_after_seconds: int = 300
    title: str = "家庭环境监测"
    expected_lan_ip: Optional[str] = None
    expected_lan_ips: List[str] = field(default_factory=list)
    env_station: EnvStationConfig = field(default_factory=EnvStationConfig)
    nodes: List[NodeConfig] = field(default_factory=list)

    def node(self, node_id: str) -> NodeConfig:
        for n in self.nodes:
            if n.id == node_id:
                return n
        return NodeConfig(id=node_id, name=node_id)

    @property
    def node_ids(self) -> List[str]:
        return [n.id for n in self.nodes]


def _parse_nodes(raw: dict) -> List[NodeConfig]:
    nodes = []
    for node_id, spec in (raw or {}).items():
        spec = spec or {}
        cal = {}
        for metric, c in (spec.get("calibration") or {}).items():
            c = c or {}
            cal[metric] = Calibration(a=float(c.get("a", 1.0)), b=float(c.get("b", 0.0)))
        nodes.append(
            NodeConfig(
                id=str(node_id),
                name=str(spec.get("name", node_id)),
                device=str(spec["device"]) if spec.get("device") else None,
                calibration=cal,
            )
        )
    return nodes


def load_settings(path: Optional[str]) -> Settings:
    data: dict = {}
    base_dir = os.getcwd()
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        base_dir = os.path.dirname(os.path.abspath(path))

    mqtt = data.get("mqtt") or {}
    http = data.get("http") or {}
    storage = data.get("storage") or {}
    network = data.get("network") or {}
    env_raw = data.get("env_station") or {}
    env_cfg = EnvStationConfig(
        enabled=bool(env_raw.get("enabled", False)),
        url=str(env_raw.get("url", EnvStationConfig.url)).rstrip("/"),
        node_id=str(env_raw.get("node_id", EnvStationConfig.node_id)),
        poll_interval=float(env_raw.get("poll_interval", EnvStationConfig.poll_interval)),
        timeout=float(env_raw.get("timeout", EnvStationConfig.timeout)),
    )
    expected_ips: List[str] = []
    if network.get("expected_lan_ip"):
        expected_ips.append(str(network["expected_lan_ip"]).strip())
    for ip in network.get("expected_lan_ips") or []:
        ip_s = str(ip).strip()
        if ip_s and ip_s not in expected_ips:
            expected_ips.append(ip_s)

    s = Settings(
        mqtt_host=mqtt.get("host", Settings.mqtt_host),
        mqtt_port=int(mqtt.get("port", Settings.mqtt_port)),
        mqtt_username=mqtt.get("username"),
        mqtt_password=mqtt.get("password"),
        topic_prefix=mqtt.get("topic_prefix", Settings.topic_prefix),
        http_host=http.get("host", Settings.http_host),
        http_port=int(http.get("port", Settings.http_port)),
        db_path=storage.get("path", Settings.db_path),
        raw_retention_days=int(storage.get("raw_retention_days", Settings.raw_retention_days)),
        aqi_standard=str(data.get("aqi_standard", Settings.aqi_standard)).lower(),
        pm_correction=str(data.get("pm_correction", Settings.pm_correction)).lower(),
        offline_after_seconds=int(data.get("offline_after_seconds", Settings.offline_after_seconds)),
        title=str(data.get("title", Settings.title)),
        expected_lan_ip=expected_ips[0] if expected_ips else None,
        expected_lan_ips=expected_ips,
        env_station=env_cfg,
        nodes=_parse_nodes(data.get("nodes") or {}),
    )
    if s.aqi_standard not in ("cn", "us"):
        raise ValueError("aqi_standard must be 'cn' or 'us'")
    if s.pm_correction not in ("none", "epa2021"):
        raise ValueError("pm_correction must be 'none' or 'epa2021'")
    if not os.path.isabs(s.db_path):
        s.db_path = os.path.join(base_dir, s.db_path)
    return s
