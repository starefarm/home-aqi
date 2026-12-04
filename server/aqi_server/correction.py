"""Sensor corrections applied on the server.

Firmware publishes *raw* values. Every correction lives here so it can be
changed – and re-applied to historical data – without re-flashing nodes.

Pipeline (see :func:`process`):

1. per-node linear calibration ``y = a * x + b`` (from co-location runs)
2. humidity re-computed if the temperature was offset-corrected
3. optional PM2.5 correction (``epa2021``) for Plantower sensors
"""

from __future__ import annotations

import math
from typing import Dict, Mapping, Optional

from .config import Calibration, NodeConfig, Settings


def apply_linear(value: Optional[float], cal: Optional[Calibration]) -> Optional[float]:
    if value is None:
        return None
    if cal is None:
        return value
    return cal.a * value + cal.b


def _svp(t_c: float) -> float:
    """Saturation vapour pressure over water (Magnus, hPa)."""
    return 6.112 * math.exp(17.62 * t_c / (243.12 + t_c))


def rh_at_temperature(rh: float, t_measured: float, t_true: float) -> float:
    """Re-express relative humidity at a corrected temperature.

    The absolute water content is unchanged; only the temperature the sensor
    *thought* it was at differs (e.g. self-heating inside the enclosure).
    """
    out = rh * _svp(t_measured) / _svp(t_true)
    return max(0.0, min(100.0, out))


def epa2021(pm25_cf1: float, rh: float) -> float:
    """US EPA 2021 nationwide correction for Plantower PMS5003 (PurpleAir).

    Barkjohn et al. 2021 / EPA AirNow Fire & Smoke Map, extended for high
    concentrations. Input is the CF=1 PM2.5 value and relative humidity (%).
    """
    pa = max(0.0, pm25_cf1)
    if pa == 0:
        return 0.0
    if pa < 30:
        out = 0.524 * pa - 0.0862 * rh + 5.75
    elif pa < 50:
        w = pa / 20 - 3 / 2
        out = (0.786 * w + 0.524 * (1 - w)) * pa - 0.0862 * rh + 5.75
    elif pa < 210:
        out = 0.786 * pa - 0.0862 * rh + 5.75
    elif pa < 260:
        w = pa / 50 - 21 / 5
        out = (
            (0.69 * w + 0.786 * (1 - w)) * pa
            - 0.0862 * rh * (1 - w)
            + 2.966 * w
            + 5.75 * (1 - w)
            + 8.84e-4 * pa**2 * w
        )
    else:
        out = 2.966 + 0.69 * pa + 8.84e-4 * pa**2
    return max(0.0, out)


def process(raw: Mapping[str, float], node: NodeConfig, settings: Settings) -> Dict[str, Optional[float]]:
    """Turn raw readings of one node into display values.

    ``raw`` maps metric -> value (latest or averaged). Returned dict contains
    the calibrated / corrected metrics plus ``pm25_raw`` for transparency and
    ``pm25_correction`` describing what was applied.
    """
    cal = node.calibration
    out: Dict[str, Optional[float]] = {}
    for metric, value in raw.items():
        c = cal.get(metric)
        if c is None and metric == "pm25_cf1":
            c = cal.get("pm25")  # same optical channel
        out[metric] = apply_linear(value, c)

    t_raw, h_raw = raw.get("temperature"), raw.get("humidity")
    if t_raw is not None and h_raw is not None and "temperature" in cal:
        h = rh_at_temperature(h_raw, t_raw, out["temperature"])  # type: ignore[arg-type]
        out["humidity"] = apply_linear(h, cal.get("humidity"))

    if "pm25" in raw:
        out["pm25_raw"] = raw["pm25"]
        method = "none"
        if settings.pm_correction == "epa2021":
            src = out.get("pm25_cf1", out.get("pm25"))
            rh = out.get("humidity")
            if src is not None and rh is not None:
                out["pm25"] = epa2021(src, rh)
                method = "epa2021"
            else:
                method = "none (no humidity)"
        out["pm25_correction"] = method  # type: ignore[assignment]

    # 物理一致性保护：PM10 定义上包含 PM2.5，避免仅修正 PM2.5 后出现 PM2.5 > PM10
    if out.get("pm10") is not None and out.get("pm25") is not None:
        out["pm10"] = max(out["pm10"], out["pm25"])  # type: ignore[type-var]
    return out
