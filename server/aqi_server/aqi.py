"""AQI calculation.

* ``cn`` – 中国 HJ 633-2012《环境空气质量指数（AQI）技术规定》
* ``us`` – US EPA AQI with the 2024 PM2.5 breakpoint revision

Officially both standards use 24 h averages for PM. For indoor display we
also compute a "real-time" AQI from the 1 h rolling mean and label it as such.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------- China -----
_CN_IAQI = [0, 50, 100, 150, 200, 300, 400, 500]
_CN_BP: Dict[str, List[float]] = {
    "pm25": [0, 35, 75, 115, 150, 250, 350, 500],
    "pm10": [0, 50, 150, 250, 350, 420, 500, 600],
}
_CN_LEVELS: List[Tuple[float, str, str]] = [
    (50, "优", "#00e400"),
    (100, "良", "#ffff00"),
    (150, "轻度污染", "#ff7e00"),
    (200, "中度污染", "#ff0000"),
    (300, "重度污染", "#99004c"),
    (math.inf, "严重污染", "#7e0023"),
]

# ------------------------------------------------------------------- US -----
# (C_lo, C_hi, I_lo, I_hi)
_US_BP: Dict[str, List[Tuple[float, float, int, int]]] = {
    "pm25": [
        (0.0, 9.0, 0, 50),
        (9.1, 35.4, 51, 100),
        (35.5, 55.4, 101, 150),
        (55.5, 125.4, 151, 200),
        (125.5, 225.4, 201, 300),
        (225.5, 325.4, 301, 500),
    ],
    "pm10": [
        (0, 54, 0, 50),
        (55, 154, 51, 100),
        (155, 254, 101, 150),
        (255, 354, 151, 200),
        (355, 424, 201, 300),
        (425, 604, 301, 500),
    ],
}
_US_LEVELS: List[Tuple[float, str, str]] = [
    (50, "良好", "#00e400"),
    (100, "中等", "#ffff00"),
    (150, "对敏感人群不健康", "#ff7e00"),
    (200, "不健康", "#ff0000"),
    (300, "非常不健康", "#8f3f97"),
    (math.inf, "危险", "#7e0023"),
]

_LABELS = {"pm25": "PM2.5", "pm10": "PM10"}


def _valid(c: Optional[float]) -> bool:
    return c is not None and isinstance(c, (int, float)) and math.isfinite(c)


def iaqi_cn(metric: str, c: Optional[float]) -> Optional[int]:
    """Individual AQI per HJ 633-2012 (rounded up as the standard requires)."""
    if not _valid(c):
        return None
    c = max(0.0, float(c))
    bps = _CN_BP[metric]
    if c >= bps[-1]:
        return 500
    for i in range(len(bps) - 1):
        lo, hi = bps[i], bps[i + 1]
        if c <= hi:
            ilo, ihi = _CN_IAQI[i], _CN_IAQI[i + 1]
            return int(math.ceil((ihi - ilo) / (hi - lo) * (c - lo) + ilo - 1e-9))
    return 500  # pragma: no cover


def iaqi_us(metric: str, c: Optional[float]) -> Optional[int]:
    """Individual AQI per US EPA (2024 PM2.5 breakpoints)."""
    if not _valid(c):
        return None
    c = max(0.0, float(c))
    # EPA truncation rules: PM2.5 to 0.1 µg/m³, PM10 to integer
    c = math.floor(c * 10) / 10 if metric == "pm25" else math.floor(c)
    for clo, chi, ilo, ihi in _US_BP[metric]:
        if c <= chi:
            c_eff = max(c, clo)
            return int(round((ihi - ilo) / (chi - clo) * (c_eff - clo) + ilo))
    return 500


def level_for(standard: str, aqi: int) -> Tuple[str, str]:
    table = _CN_LEVELS if standard == "cn" else _US_LEVELS
    for upper, label, color in table:
        if aqi <= upper:
            return label, color
    return table[-1][1], table[-1][2]  # pragma: no cover


def compute_aqi(standard: str, pm25: Optional[float], pm10: Optional[float]) -> Optional[dict]:
    """Return ``{aqi, level, color, primary, iaqi}`` or ``None`` if no data."""
    fn = iaqi_cn if standard == "cn" else iaqi_us
    iaqi = {"pm25": fn("pm25", pm25), "pm10": fn("pm10", pm10)}
    present = {k: v for k, v in iaqi.items() if v is not None}
    if not present:
        return None
    primary_key = max(present, key=lambda k: present[k])
    aqi = present[primary_key]
    label, color = level_for(standard, aqi)
    # HJ 633: 首要污染物 is only reported when AQI > 50
    primary = _LABELS[primary_key] if aqi > 50 else None
    return {"aqi": aqi, "level": label, "color": color, "primary": primary, "iaqi": iaqi}


def levels(standard: str) -> List[dict]:
    table = _CN_LEVELS if standard == "cn" else _US_LEVELS
    out, lower = [], 0
    for upper, label, color in table:
        out.append({"min": lower, "max": None if math.isinf(upper) else int(upper), "label": label, "color": color})
        lower = int(upper) + 1 if not math.isinf(upper) else lower
    return out
