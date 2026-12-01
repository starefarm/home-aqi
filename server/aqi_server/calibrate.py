"""Co-location calibration.

Put all nodes side by side for 24–48 h (include a cooking / incense spike and
a clean period), then run::

    python -m aqi_server calibrate --config config.yaml \
        --start "2026-12-05 20:00" --end "2026-12-07 20:00"

Each node is fitted against the reference (a chosen node, or by default the
mean of all nodes) with ordinary least squares ``ref = a * node + b``. The
output is a YAML snippet to paste under ``nodes.<id>.calibration``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .config import Settings
from .storage import Storage


def linear_fit(xs: List[float], ys: List[float]) -> Tuple[float, float, float]:
    """Return (a, b, r2) for y = a*x + b."""
    n = len(xs)
    if n < 3:
        raise ValueError("need at least 3 points")
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0:
        raise ValueError("node values are constant; widen the window or add a pollution event")
    a = sxy / sxx
    b = my - a * mx
    r2 = (sxy * sxy) / (sxx * syy) if syy > 0 else 1.0
    return a, b, r2


def parse_time(s: str) -> float:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except ValueError:
            pass
    raise ValueError(f"cannot parse time {s!r}")


def calibrate(settings: Settings, storage: Storage, start: float, end: float, metrics: List[str],
              reference: Optional[str] = None, bucket: int = 300) -> Dict[str, Dict[str, dict]]:
    data = storage.bucketed(start, end, bucket, metrics=metrics)
    nodes = sorted(data)
    if reference and reference not in data:
        raise ValueError(f"reference node {reference!r} has no data in the window")
    results: Dict[str, Dict[str, dict]] = {}
    for metric in metrics:
        buckets = sorted({b for n in nodes for b in data[n] if metric in data[n][b]})
        ref: Dict[int, float] = {}
        for b in buckets:
            vals = {n: data[n][b][metric] for n in nodes if metric in data[n].get(b, {})}
            if reference:
                if reference in vals:
                    ref[b] = vals[reference]
            elif len(vals) == len(nodes):  # only buckets where every node reported
                ref[b] = sum(vals.values()) / len(vals)
        for n in nodes:
            pairs = [(data[n][b][metric], ref[b]) for b in ref if metric in data[n].get(b, {})]
            if len(pairs) < 12:
                continue
            xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
            a, b, r2 = linear_fit(xs, ys)
            if n == reference:
                a, b = 1.0, 0.0
            results.setdefault(n, {})[metric] = {"a": a, "b": b, "r2": r2, "n": len(pairs)}
    return results


def format_yaml(results: Dict[str, Dict[str, dict]]) -> str:
    lines = ["nodes:"]
    for node, metrics in results.items():
        lines.append(f"  {node}:")
        lines.append("    calibration:")
        for metric, r in metrics.items():
            lines.append(f"      {metric}: {{a: {r['a']:.4f}, b: {r['b']:.3f}}}   # R²={r['r2']:.3f}, n={r['n']}")
    return "\n".join(lines)


def run(settings: Settings, start: str, end: str, metrics: List[str], reference: Optional[str]) -> int:
    storage = Storage(settings.db_path)
    results = calibrate(settings, storage, parse_time(start), parse_time(end), metrics, reference)
    if not results:
        print("没有足够的数据（每个节点每个指标至少需要 12 个 5 分钟桶）。")
        return 1
    for node, ms in results.items():
        for m, r in ms.items():
            warn = "  ⚠ R² 偏低，检查节点是否放在一起 / 是否有污染事件" if r["r2"] < 0.8 and node != reference else ""
            print(f"{node:>12} {m:<12} a={r['a']:.4f} b={r['b']:+.3f} R²={r['r2']:.3f} n={r['n']}{warn}")
    print("\n# 复制到 config.yaml：\n" + format_yaml(results))
    return 0
