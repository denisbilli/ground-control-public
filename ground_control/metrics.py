from __future__ import annotations

from statistics import mean

from ground_control.models import MetricsSummary, Packet, Scenario


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    sorted_values = sorted(values)
    idx = int((len(sorted_values) - 1) * q)
    return float(sorted_values[idx])


def classify_bottleneck(
    packet_delivery_ratio: float,
    avg_gs_util: float,
    avg_buffer_util: float,
    packets_expired: int,
    packets_dropped_buffer_full: int,
    average_hop_count: float,
    policy: str,
) -> str:
    if avg_gs_util > 0.85 and packet_delivery_ratio < 0.9:
        return "ground_capacity"
    if avg_gs_util < 0.25 and packet_delivery_ratio < 0.9:
        return "missing_ground_visibility"
    if average_hop_count > 5.0 and packet_delivery_ratio < 0.9:
        return "insufficient_isl_degree"
    if packets_expired > packets_dropped_buffer_full and packet_delivery_ratio < 0.9:
        return "insufficient_isl_capacity"
    if avg_buffer_util > 0.90 and packets_dropped_buffer_full > 0:
        return "buffer_too_small"
    if policy in {"direct", "dtn"} and packet_delivery_ratio < 0.9:
        return "routing_policy_inefficient"
    if packets_expired > 0 and packet_delivery_ratio < 0.9:
        return "event_resilience_problem"
    return "unknown"


def _worst_quarter_drop_pct(
    timeline: list,
    time_step_seconds: int,
    quarter_minutes: int = 25,
) -> float:
    """Drop+expired rate in the worst consecutive 25-minute window."""
    if not timeline:
        return 0.0
    window_steps = max(1, (quarter_minutes * 60) // time_step_seconds)
    worst = 0.0
    for start in range(len(timeline)):
        window = timeline[start : start + window_steps]
        gen = sum(t.packets_generated_step for t in window)
        lost = sum(t.packets_expired_step + t.packets_dropped_step for t in window)
        if gen > 0:
            worst = max(worst, lost / gen * 100.0)
    return min(100.0, worst)


def build_metrics_summary(
    scenario: Scenario,
    policy: str,
    generated_packets: list[Packet],
    delivered_packets: list[Packet],
    expired_packets: list[Packet],
    dropped_packets: list[Packet],
    buffered_packets: list[Packet],
    buffer_util_acc: dict[str, float],
    gs_util_acc: dict[str, float],
    steps: int,
    timeline: list | None = None,
) -> MetricsSummary:
    latencies = [packet.delivered_at - packet.created_at for packet in delivered_packets if packet.delivered_at is not None]
    hop_counts = [packet.hop_count for packet in delivered_packets]

    packets_generated = len(generated_packets)
    packets_delivered = len(delivered_packets)
    packets_expired = len(expired_packets)
    packets_dropped = len(dropped_packets)

    pdr = (packets_delivered / packets_generated) if packets_generated > 0 else 0.0
    average_latency = mean(latencies) if latencies else 0.0
    p50_latency = _quantile(latencies, 0.50)
    p95_latency = _quantile(latencies, 0.95)
    max_latency = float(max(latencies)) if latencies else 0.0
    average_hop_count = mean(hop_counts) if hop_counts else 0.0

    ground_station_utilization = {
        gs.id: gs_util_acc.get(gs.id, 0.0) / steps for gs in scenario.ground_stations
    }
    satellite_buffer_utilization = {
        sat.id: buffer_util_acc.get(sat.id, 0.0) / steps for sat in scenario.satellites
    }

    most_congested_satellite = (
        max(satellite_buffer_utilization.items(), key=lambda kv: kv[1])[0]
        if satellite_buffer_utilization
        else None
    )
    most_congested_ground_station = (
        max(ground_station_utilization.items(), key=lambda kv: kv[1])[0]
        if ground_station_utilization
        else None
    )

    avg_gs_util = mean(ground_station_utilization.values()) if ground_station_utilization else 0.0
    avg_buffer_util = mean(satellite_buffer_utilization.values()) if satellite_buffer_utilization else 0.0
    bottleneck = classify_bottleneck(
        packet_delivery_ratio=pdr,
        avg_gs_util=avg_gs_util,
        avg_buffer_util=avg_buffer_util,
        packets_expired=packets_expired,
        packets_dropped_buffer_full=packets_dropped,
        average_hop_count=average_hop_count,
        policy=policy,
    )

    # --- Paper-compatible per-class metrics ---
    def _pct_by_priority(packets: list[Packet], priority: str, denom: int) -> float:
        count = sum(1 for p in packets if p.priority == priority)
        return count / denom * 100.0 if denom > 0 else 0.0

    gen_cmd = sum(1 for p in generated_packets if p.priority == "command")
    gen_tel = sum(1 for p in generated_packets if p.priority == "telemetry")
    gen_blk = sum(1 for p in generated_packets if p.priority == "bulk")

    useful_cmd = _pct_by_priority(delivered_packets, "command", gen_cmd) if gen_cmd else 100.0
    useful_tel = _pct_by_priority(delivered_packets, "telemetry", gen_tel) if gen_tel else 100.0
    useful_blk = _pct_by_priority(delivered_packets, "bulk", gen_blk) if gen_blk else 100.0

    drop_pct = packets_dropped / packets_generated * 100.0 if packets_generated > 0 else 0.0
    ttl_drop_pct = packets_expired / packets_generated * 100.0 if packets_generated > 0 else 0.0
    buffered_end_pct = len(buffered_packets) / packets_generated * 100.0 if packets_generated > 0 else 0.0

    worst_q = _worst_quarter_drop_pct(
        timeline or [],
        time_step_seconds=scenario.time_step_seconds,
    )

    return MetricsSummary(
        packets_generated=packets_generated,
        packets_delivered=packets_delivered,
        packets_expired=packets_expired,
        packets_dropped_buffer_full=packets_dropped,
        packets_buffered_at_end=len(buffered_packets),
        packet_delivery_ratio=pdr,
        average_latency_seconds=average_latency,
        p50_latency_seconds=p50_latency,
        p95_latency_seconds=p95_latency,
        max_latency_seconds=max_latency,
        average_hop_count=average_hop_count,
        ground_station_utilization=ground_station_utilization,
        satellite_buffer_utilization=satellite_buffer_utilization,
        most_congested_satellite=most_congested_satellite,
        most_congested_ground_station=most_congested_ground_station,
        bottleneck_classification=bottleneck,
        useful_command_pct=useful_cmd,
        useful_telemetry_pct=useful_tel,
        useful_bulk_pct=useful_blk,
        bulk_miss_pct=max(0.0, 100.0 - useful_blk),
        drop_pct=drop_pct,
        ttl_drop_pct=ttl_drop_pct,
        buffered_at_end_pct=buffered_end_pct,
        worst_quarter_drop_pct=worst_q,
    )
