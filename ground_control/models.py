from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class SLA:
    max_latency_seconds: int
    min_delivery_ratio: float


@dataclass(slots=True)
class DataGeneration:
    mb_per_minute: float
    priority: str
    packet_size_mb: float
    ttl_seconds: int


@dataclass(slots=True)
class Satellite:
    id: str
    plane: int
    initial_phase_deg: float
    buffer_mb: float
    data_generation: DataGeneration


@dataclass(slots=True)
class GroundStation:
    id: str
    lat: float
    lon: float
    capacity_mbps: float
    cost_per_minute: float
    available: bool = True


@dataclass(slots=True)
class LinkModel:
    sat_ground_range_km: float
    rf_isl_range_km: float
    laser_isl_range_km: float
    rf_capacity_mbps: float
    laser_capacity_mbps: float
    max_rf_degree: int
    max_laser_degree: int
    link_failure_probability: float


@dataclass(slots=True)
class RoutingConfig:
    policy: str
    allow_store_and_forward: bool
    gateway_election: str


@dataclass(slots=True)
class Event:
    time_minute: int
    type: str
    target: str | None = None
    duration_minutes: int = 0
    parameters: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Scenario:
    name: str
    duration_minutes: int
    time_step_seconds: int
    random_seed: int
    sla: SLA
    satellites: list[Satellite]
    ground_stations: list[GroundStation]
    link_model: LinkModel
    routing: RoutingConfig
    events: list[Event] = field(default_factory=list)


@dataclass(slots=True)
class Packet:
    id: str
    source_satellite_id: str
    created_at: int
    size_mb: float
    priority: str
    ttl_seconds: int
    current_node_id: str
    delivered_at: int | None = None
    expired: bool = False
    hop_count: int = 0
    path: list[str] = field(default_factory=list)
    dropped_buffer_full: bool = False

    def is_expired(self, now_seconds: int) -> bool:
        return (now_seconds - self.created_at) > self.ttl_seconds


@dataclass(slots=True)
class Link:
    node_a: str
    node_b: str
    kind: str
    capacity_mbps: float
    distance_km: float
    available: bool = True
    residual_mb_step: float = 0.0
    used_mb_step: float = 0.0

    def key(self) -> tuple[str, str, str]:
        left, right = sorted((self.node_a, self.node_b))
        return left, right, self.kind


@dataclass(slots=True)
class RoutingDecision:
    packet_id: str
    from_node: str
    to_node: str | None
    reason: str


@dataclass(slots=True)
class StepTelemetry:
    time_seconds: int
    packets_generated_step: int = 0
    packets_delivered_step: int = 0
    packets_expired_step: int = 0
    packets_dropped_step: int = 0
    buffered_total_step: int = 0


@dataclass(slots=True)
class SimulationState:
    time_seconds: int
    active_sat_down_until: dict[str, int]
    active_gs_down_until: dict[str, int]
    traffic_spike_until: dict[str, int]
    traffic_spike_multipliers: dict[str, float] = field(default_factory=dict)  # per-satellite multiplier
    jamming_factor: float = 1.0


@dataclass(slots=True)
class MetricsSummary:
    packets_generated: int
    packets_delivered: int
    packets_expired: int
    packets_dropped_buffer_full: int
    packets_buffered_at_end: int
    packet_delivery_ratio: float
    average_latency_seconds: float
    p50_latency_seconds: float
    p95_latency_seconds: float
    max_latency_seconds: float
    average_hop_count: float
    ground_station_utilization: dict[str, float]
    satellite_buffer_utilization: dict[str, float]
    most_congested_satellite: str | None
    most_congested_ground_station: str | None
    bottleneck_classification: str
    # Paper-compatible metrics (normalised to [0, 100] %, paper §2 semantics)
    useful_command_pct: float = 0.0
    useful_telemetry_pct: float = 0.0
    useful_bulk_pct: float = 0.0
    bulk_miss_pct: float = 0.0   # max(0, 100 - useful_bulk_pct)
    drop_pct: float = 0.0        # admission-control / buffer-full drops / generated
    ttl_drop_pct: float = 0.0   # TTL-expired / generated
    buffered_at_end_pct: float = 0.0
    worst_quarter_drop_pct: float = 0.0  # worst 25-min window (expired+dropped)/generated


@dataclass(slots=True)
class SimulationResult:
    scenario_name: str
    policy: str
    summary: MetricsSummary
    timeline: list[StepTelemetry]
    packets: list[Packet]
    links_timeline: list[dict[str, Any]]
    routing_decisions: list[RoutingDecision]
