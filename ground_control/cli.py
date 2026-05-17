from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from ground_control.scenario_loader import ScenarioValidationError, load_scenario
from ground_control.simulator import run_simulation


def _configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )


def _summary_dict(result) -> dict:
    s = result.summary
    return {
        "scenario": result.scenario_name,
        "policy": result.policy,
        "packets_generated": s.packets_generated,
        "packets_delivered": s.packets_delivered,
        "packet_delivery_ratio": round(s.packet_delivery_ratio, 4),
        "useful_command_pct": round(s.useful_command_pct, 2),
        "useful_telemetry_pct": round(s.useful_telemetry_pct, 2),
        "useful_bulk_pct": round(s.useful_bulk_pct, 2),
        "bulk_miss_pct": round(s.bulk_miss_pct, 2),
        "drop_pct": round(s.drop_pct, 2),
        "ttl_drop_pct": round(s.ttl_drop_pct, 2),
        "worst_quarter_drop_pct": round(s.worst_quarter_drop_pct, 2),
        "p50_latency_seconds": round(s.p50_latency_seconds, 1),
        "p95_latency_seconds": round(s.p95_latency_seconds, 1),
        "average_hop_count": round(s.average_hop_count, 2),
        "bottleneck": s.bottleneck_classification,
    }


def run_command(args: argparse.Namespace) -> int:
    try:
        scenario = load_scenario(args.scenario)
    except (FileNotFoundError, ScenarioValidationError) as exc:
        logging.error("%s", exc)
        return 1

    result = run_simulation(scenario)
    out = _summary_dict(result)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(out, indent=2))
    logging.info("Output written to %s/summary.json", out_dir)
    return 0


def compare_command(args: argparse.Namespace) -> int:
    try:
        scenario = load_scenario(args.scenario)
    except (FileNotFoundError, ScenarioValidationError) as exc:
        logging.error("%s", exc)
        return 1

    policies = [p.strip() for p in args.policies.split(",") if p.strip()]
    if not policies:
        logging.error("No valid policies specified")
        return 1

    rows = []
    for policy in policies:
        result = run_simulation(scenario, policy_override=policy)
        rows.append(_summary_dict(result))

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "compare.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(rows, indent=2))
    best = max(rows, key=lambda r: r["packet_delivery_ratio"])
    logging.info("Best policy: %s (PDR=%.3f)", best["policy"], best["packet_delivery_ratio"])
    logging.info("Output written to %s/compare.json", out_dir)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ground-control",
        description="Ground Control — LEO satellite network policy simulator",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run a single policy simulation")
    run_p.add_argument("--scenario", required=True, metavar="SCENARIO.json")
    run_p.add_argument("--out", default="runs/run_001", metavar="DIR")
    run_p.set_defaults(func=run_command)

    cmp_p = sub.add_parser("compare", help="Compare multiple routing policies")
    cmp_p.add_argument("--scenario", required=True, metavar="SCENARIO.json")
    cmp_p.add_argument(
        "--policies",
        default="direct,dtn,topology_gateway",
        metavar="P1,P2,...",
        help="Comma-separated list of policies (default: direct,dtn,topology_gateway)",
    )
    cmp_p.add_argument("--out", default="runs/compare_001", metavar="DIR")
    cmp_p.set_defaults(func=compare_command)

    args = parser.parse_args()
    _configure_logging(args.verbose)
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
