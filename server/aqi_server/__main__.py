"""Command line entry point: ``python -m aqi_server <command>``."""

from __future__ import annotations

import argparse
import logging
import sys

from .config import load_settings


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="aqi_server", description="ESP32 家庭空气质量监测 – 本机服务")
    parser.add_argument("-c", "--config", default=None, help="config.yaml 路径")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("serve", help="启动 MQTT 采集 + 看板（默认）")

    p_cal = sub.add_parser("calibrate", help="并排校准：计算各节点线性系数")
    p_cal.add_argument("--start", required=True, help='开始时间，如 "2026-12-05 20:00"')
    p_cal.add_argument("--end", required=True, help="结束时间")
    p_cal.add_argument("--metrics", default="pm25,pm10,temperature,humidity", help="逗号分隔")
    p_cal.add_argument("--reference", default=None, help="基准节点 id（默认用所有节点均值）")

    p_sim = sub.add_parser("simulate", help="生成假数据（无硬件开发用）")
    p_sim.add_argument("mode", choices=["live", "backfill"])
    p_sim.add_argument("--nodes", default="living,bedroom,kitchen")
    p_sim.add_argument("--hours", type=float, default=48)
    p_sim.add_argument("--interval", type=float, default=5)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings(args.config)

    if args.cmd in (None, "serve"):
        import uvicorn

        from .app import create_app

        uvicorn.run(create_app(settings), host=settings.http_host, port=settings.http_port, log_level="info")
        return 0
    if args.cmd == "calibrate":
        from .calibrate import run

        return run(settings, args.start, args.end, [m.strip() for m in args.metrics.split(",")], args.reference)
    if args.cmd == "simulate":
        from . import simulate

        nodes = [n.strip() for n in args.nodes.split(",") if n.strip()]
        if args.mode == "backfill":
            return simulate.backfill(settings, args.hours, nodes)
        return simulate.live(settings, nodes, args.interval)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
