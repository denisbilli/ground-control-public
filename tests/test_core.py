"""
Core simulation engine invariant tests.

Covers:
- Basic simulation runs and produces non-trivial metrics
- Metric bounds: useful_*_pct ∈ [0, 100], PDR ∈ [0, 1]
- Priority normalisation (command/telemetry/bulk + legacy aliases)
- direct policy enforces no carry-over across steps
- compare: topology_gateway ≥ direct on PDR (on this scenario)
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ground_control.dtn import normalize_priority
from ground_control.scenario_loader import load_scenario
from ground_control.simulator import Simulator, run_simulation

SCENARIO = Path("examples/oneweb_demo.json")


# ---------------------------------------------------------------------------
# Basic smoke test
# ---------------------------------------------------------------------------

def test_simulation_runs_and_produces_metrics() -> None:
    scenario = load_scenario(SCENARIO)
    result = run_simulation(scenario, policy_override="dtn")
    s = result.summary

    assert s.packets_generated > 0
    assert s.packets_delivered >= 0
    assert 0.0 <= s.packet_delivery_ratio <= 1.0
    assert len(result.timeline) > 0


# ---------------------------------------------------------------------------
# Metric bounds — all policies
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("policy", ["direct", "dtn", "topology_gateway"])
def test_metric_bounds(policy: str) -> None:
    scenario = load_scenario(SCENARIO)
    result = run_simulation(scenario, policy_override=policy)
    s = result.summary

    assert 0.0 <= s.useful_command_pct <= 100.0, f"{policy}: useful_command_pct out of bounds"
    assert 0.0 <= s.useful_telemetry_pct <= 100.0, f"{policy}: useful_telemetry_pct out of bounds"
    assert 0.0 <= s.useful_bulk_pct <= 100.0, f"{policy}: useful_bulk_pct out of bounds"
    assert 0.0 <= s.bulk_miss_pct <= 100.0, f"{policy}: bulk_miss_pct out of bounds"
    assert 0.0 <= s.drop_pct <= 100.0, f"{policy}: drop_pct out of bounds"
    assert 0.0 <= s.ttl_drop_pct <= 100.0, f"{policy}: ttl_drop_pct out of bounds"
    assert 0.0 <= s.worst_quarter_drop_pct <= 100.0, f"{policy}: worst_quarter_drop_pct out of bounds"

    # useful + miss must not exceed 100 (they are complementary for bulk class)
    assert s.useful_bulk_pct + s.bulk_miss_pct <= 100.0 + 1e-6, (
        f"{policy}: useful_bulk_pct ({s.useful_bulk_pct:.2f}) + "
        f"bulk_miss_pct ({s.bulk_miss_pct:.2f}) > 100"
    )

    # Conservation: delivered + expired + dropped ≤ generated
    total_lost = s.packets_expired + s.packets_dropped_buffer_full
    assert s.packets_delivered + total_lost <= s.packets_generated + 1, (
        f"{policy}: delivered ({s.packets_delivered}) + lost ({total_lost}) "
        f"> generated ({s.packets_generated})"
    )


# ---------------------------------------------------------------------------
# direct policy: no carry-over across steps
# ---------------------------------------------------------------------------

def test_direct_policy_forces_no_store_and_forward() -> None:
    """Simulator must set _allow_store_and_forward=False for 'direct',
    even when the scenario JSON has allow_store_and_forward=true."""
    scenario = load_scenario(SCENARIO)
    # Force allow_store_and_forward=True in scenario to verify override
    object.__setattr__(scenario.routing, "allow_store_and_forward", True)

    sim = Simulator(scenario, policy_override="direct")
    assert sim._allow_store_and_forward is False, (
        "direct policy must override allow_store_and_forward to False"
    )


def test_dtn_policy_respects_scenario_snf() -> None:
    """dtn policy must not suppress allow_store_and_forward from scenario."""
    scenario = load_scenario(SCENARIO)
    sim = Simulator(scenario, policy_override="dtn")
    assert sim._allow_store_and_forward == scenario.routing.allow_store_and_forward


# ---------------------------------------------------------------------------
# Priority normalisation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("command", "command"),
    ("telemetry", "telemetry"),
    ("bulk", "bulk"),
    # Legacy aliases
    ("critical", "command"),
    ("high", "telemetry"),
    ("normal", "bulk"),
    ("low", "bulk"),
])
def test_normalize_priority(raw: str, expected: str) -> None:
    assert normalize_priority(raw) == expected


def test_normalize_priority_unknown_passthrough() -> None:
    """Unknown strings must be returned as-is (graceful degradation)."""
    assert normalize_priority("exotic_class") == "exotic_class"


# ---------------------------------------------------------------------------
# Scenario loader: priority normalisation end-to-end
# ---------------------------------------------------------------------------

def test_scenario_loader_normalises_priority() -> None:
    """All satellites in the demo scenario use 'bulk' after normalisation."""
    scenario = load_scenario(SCENARIO)
    for sat in scenario.satellites:
        assert sat.data_generation.priority in ("command", "telemetry", "bulk"), (
            f"Satellite {sat.id} has unnormalised priority: {sat.data_generation.priority}"
        )


# ---------------------------------------------------------------------------
# Comparative: topology_gateway should not be worse than direct
# ---------------------------------------------------------------------------

def test_topology_gateway_not_worse_than_direct_pdr() -> None:
    """On the 60-sat/12-GW scenario, topology_gateway PDR ≥ direct PDR."""
    scenario = load_scenario(SCENARIO)
    direct = run_simulation(scenario, policy_override="direct")
    tg = run_simulation(scenario, policy_override="topology_gateway")

    assert tg.summary.packet_delivery_ratio >= direct.summary.packet_delivery_ratio, (
        f"topology_gateway PDR ({tg.summary.packet_delivery_ratio:.4f}) "
        f"< direct PDR ({direct.summary.packet_delivery_ratio:.4f})"
    )
