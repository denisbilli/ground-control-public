from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ground_control.models import (
    DataGeneration,
    Event,
    GroundStation,
    LinkModel,
    RoutingConfig,
    SLA,
    Satellite,
    Scenario,
)
from ground_control.dtn import normalize_priority


class ScenarioValidationError(ValueError):
    pass


def _require(data: dict[str, Any], key: str) -> Any:
    if key not in data:
        raise ScenarioValidationError(f"Campo obbligatorio mancante: {key}")
    return data[key]


def _validate_positive(name: str, value: float) -> None:
    if value <= 0:
        raise ScenarioValidationError(f"{name} deve essere > 0, trovato {value}")


def _parse_satellite(raw: dict[str, Any]) -> Satellite:
    dg = _require(raw, "data_generation")
    data_generation = DataGeneration(
        mb_per_minute=float(_require(dg, "mb_per_minute")),
        priority=normalize_priority(str(_require(dg, "priority"))),
        packet_size_mb=float(_require(dg, "packet_size_mb")),
        ttl_seconds=int(_require(dg, "ttl_seconds")),
    )
    _validate_positive("data_generation.packet_size_mb", data_generation.packet_size_mb)
    _validate_positive("data_generation.ttl_seconds", data_generation.ttl_seconds)
    return Satellite(
        id=str(_require(raw, "id")),
        plane=int(_require(raw, "plane")),
        initial_phase_deg=float(_require(raw, "initial_phase_deg")),
        buffer_mb=float(_require(raw, "buffer_mb")),
        data_generation=data_generation,
    )


def _parse_ground_station(raw: dict[str, Any]) -> GroundStation:
    return GroundStation(
        id=str(_require(raw, "id")),
        lat=float(_require(raw, "lat")),
        lon=float(_require(raw, "lon")),
        capacity_mbps=float(_require(raw, "capacity_mbps")),
        cost_per_minute=float(_require(raw, "cost_per_minute")),
        available=bool(raw.get("available", True)),
    )


def _parse_event(raw: dict[str, Any]) -> Event:
    known = {"time_minute", "type", "target", "duration_minutes"}
    extras = {k: v for k, v in raw.items() if k not in known}
    return Event(
        time_minute=int(_require(raw, "time_minute")),
        type=str(_require(raw, "type")),
        target=raw.get("target"),
        duration_minutes=int(raw.get("duration_minutes", 0)),
        parameters=extras,
    )


def load_scenario(path: str | Path) -> Scenario:
    scenario_path = Path(path)
    if not scenario_path.exists():
        raise FileNotFoundError(f"Scenario non trovato: {scenario_path}")

    try:
        raw = json.loads(scenario_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScenarioValidationError(f"JSON malformato in {scenario_path}: {exc}") from exc

    sla_raw = _require(raw, "sla")
    link_raw = _require(raw, "link_model")
    routing_raw = _require(raw, "routing")

    scenario = Scenario(
        name=str(_require(raw, "name")),
        duration_minutes=int(_require(raw, "duration_minutes")),
        time_step_seconds=int(_require(raw, "time_step_seconds")),
        random_seed=int(raw.get("random_seed", 42)),
        sla=SLA(
            max_latency_seconds=int(_require(sla_raw, "max_latency_seconds")),
            min_delivery_ratio=float(_require(sla_raw, "min_delivery_ratio")),
        ),
        satellites=[_parse_satellite(s) for s in _require(raw, "satellites")],
        ground_stations=[_parse_ground_station(gs) for gs in _require(raw, "ground_stations")],
        link_model=LinkModel(
            sat_ground_range_km=float(_require(link_raw, "sat_ground_range_km")),
            rf_isl_range_km=float(_require(link_raw, "rf_isl_range_km")),
            laser_isl_range_km=float(_require(link_raw, "laser_isl_range_km")),
            rf_capacity_mbps=float(_require(link_raw, "rf_capacity_mbps")),
            laser_capacity_mbps=float(_require(link_raw, "laser_capacity_mbps")),
            max_rf_degree=int(_require(link_raw, "max_rf_degree")),
            max_laser_degree=int(_require(link_raw, "max_laser_degree")),
            link_failure_probability=float(_require(link_raw, "link_failure_probability")),
        ),
        routing=RoutingConfig(
            policy=str(_require(routing_raw, "policy")),
            allow_store_and_forward=bool(_require(routing_raw, "allow_store_and_forward")),
            gateway_election=str(_require(routing_raw, "gateway_election")),
        ),
        events=[_parse_event(e) for e in raw.get("events", [])],
    )

    _validate_positive("duration_minutes", scenario.duration_minutes)
    _validate_positive("time_step_seconds", scenario.time_step_seconds)
    if not scenario.satellites:
        raise ScenarioValidationError("Lo scenario deve contenere almeno un satellite")
    if not scenario.ground_stations:
        raise ScenarioValidationError("Lo scenario deve contenere almeno una ground station")

    return scenario
