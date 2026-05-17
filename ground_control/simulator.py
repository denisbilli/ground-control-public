from __future__ import annotations

import logging
import random
from collections import defaultdict
from dataclasses import dataclass

from ground_control.dtn import BufferManager, PRIORITY_ORDER
from ground_control.metrics import build_metrics_summary
from ground_control.models import (
    Event,
    Packet,
    RoutingDecision,
    Scenario,
    SimulationResult,
    SimulationState,
    StepTelemetry,
)
from ground_control.routing import RoutingContext, route_packet, select_gateways
from ground_control.topology import build_links, build_satellite_graph

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class EventEffects:
    sat_down: set[str]
    gs_down: set[str]
    traffic_spike_multiplier: dict[str, float]
    jamming_factor: float


class Simulator:
    def __init__(self, scenario: Scenario, policy_override: str | None = None):
        self.scenario = scenario
        self.policy = policy_override or scenario.routing.policy
        # "direct" means no packet carry-over across simulation steps: even if the
        # scenario JSON has allow_store_and_forward=true, the direct policy drops
        # any undelivered packet at the end of the step it was generated.
        self._allow_store_and_forward: bool = (
            False if self.policy == "direct" else scenario.routing.allow_store_and_forward
        )
        self.rng = random.Random(scenario.random_seed)
        self.packet_counter = 0
        self.buffer_manager = BufferManager(scenario.satellites)
        self.generated_packets: list[Packet] = []
        self.delivered_packets: list[Packet] = []
        self.expired_packets: list[Packet] = []
        self.dropped_packets: list[Packet] = []
        self.routing_decisions: list[RoutingDecision] = []
        self.links_timeline: list[dict[str, object]] = []
        self.timeline: list[StepTelemetry] = []
        self.generation_credit: dict[str, float] = defaultdict(float)
        self.buffer_util_acc: dict[str, float] = defaultdict(float)
        self.gs_util_acc: dict[str, float] = defaultdict(float)

    def _initial_state(self) -> SimulationState:
        return SimulationState(
            time_seconds=0,
            active_sat_down_until={},
            active_gs_down_until={},
            traffic_spike_until={},
            traffic_spike_multipliers={},
        )

    def _apply_events(self, state: SimulationState, step_start_sec: int) -> EventEffects:
        active_sat_down = {
            sat_id for sat_id, until_sec in state.active_sat_down_until.items() if until_sec > step_start_sec
        }
        active_gs_down = {
            gs_id for gs_id, until_sec in state.active_gs_down_until.items() if until_sec > step_start_sec
        }
        active_spike = {
            sat_id for sat_id, until_sec in state.traffic_spike_until.items() if until_sec > step_start_sec
        }
        jamming_factor = state.jamming_factor if state.jamming_factor > 0 else 1.0

        step_minute = step_start_sec // 60
        for event in self.scenario.events:
            if event.time_minute != step_minute:
                continue
            duration_sec = max(0, event.duration_minutes * 60)
            end_sec = step_start_sec + duration_sec
            if event.type == "ground_station_down" and event.target:
                state.active_gs_down_until[event.target] = end_sec
                active_gs_down.add(event.target)
            elif event.type == "satellite_down" and event.target:
                state.active_sat_down_until[event.target] = end_sec
                active_sat_down.add(event.target)
            elif event.type == "traffic_spike":
                multiplier = float(event.parameters.get("multiplier", 2.0))
                target = event.target or "ALL"
                if target == "ALL":
                    for sat in self.scenario.satellites:
                        state.traffic_spike_until[sat.id] = end_sec
                        state.traffic_spike_multipliers[sat.id] = multiplier
                        active_spike.add(sat.id)
                else:
                    state.traffic_spike_until[target] = end_sec
                    state.traffic_spike_multipliers[target] = multiplier
                    active_spike.add(target)
                state.jamming_factor = 1.0
            elif event.type == "link_jamming_area":
                reduction = float(event.parameters.get("capacity_factor", 0.5))
                state.jamming_factor = max(0.0, min(1.0, reduction))
            else:
                logger.info("Evento non supportato o senza target: %s", event.type)

        spike_multiplier = {sat.id: 1.0 for sat in self.scenario.satellites}
        for sat_id in active_spike:
            spike_multiplier[sat_id] = state.traffic_spike_multipliers.get(sat_id, 2.0)

        # Reset jamming if no active link_jamming_area in current step.
        if not any(
            e.type == "link_jamming_area"
            and e.time_minute <= step_minute
            and (e.time_minute * 60 + e.duration_minutes * 60) > step_start_sec
            for e in self.scenario.events
        ):
            state.jamming_factor = 1.0

        return EventEffects(
            sat_down=active_sat_down,
            gs_down=active_gs_down,
            traffic_spike_multiplier=spike_multiplier,
            jamming_factor=state.jamming_factor,
        )

    def _create_packet(self, sat_id: str, now_sec: int, size_mb: float, priority: str, ttl: int) -> Packet:
        self.packet_counter += 1
        packet_id = f"PKT-{self.packet_counter:08d}"
        return Packet(
            id=packet_id,
            source_satellite_id=sat_id,
            created_at=now_sec,
            size_mb=size_mb,
            priority=priority,
            ttl_seconds=ttl,
            current_node_id=sat_id,
            path=[sat_id],
        )

    def _generate_traffic(self, now_sec: int, effects: EventEffects, telemetry: StepTelemetry) -> None:
        dt = self.scenario.time_step_seconds
        for sat in self.scenario.satellites:
            if sat.id in effects.sat_down:
                continue
            dg = sat.data_generation
            multiplier = effects.traffic_spike_multiplier.get(sat.id, 1.0)
            mb_step = dg.mb_per_minute * (dt / 60.0) * multiplier
            packets_float = mb_step / dg.packet_size_mb
            self.generation_credit[sat.id] += packets_float
            to_generate = int(self.generation_credit[sat.id])
            self.generation_credit[sat.id] -= to_generate
            for _ in range(to_generate):
                packet = self._create_packet(sat.id, now_sec, dg.packet_size_mb, dg.priority, dg.ttl_seconds)
                accepted = self.buffer_manager.add_packet(sat.id, packet)
                self.generated_packets.append(packet)
                telemetry.packets_generated_step += 1
                if not accepted:
                    self.dropped_packets.append(packet)
                    telemetry.packets_dropped_step += 1

    def _find_link(self, links: list, left: str, right: str):
        for link in links:
            if not link.available:
                continue
            if (link.node_a == left and link.node_b == right) or (link.node_a == right and link.node_b == left):
                return link
        return None

    def _sort_buffer(self, sat_id: str) -> list[Packet]:
        return sorted(
            self.buffer_manager.buffers[sat_id],
            key=lambda p: (-PRIORITY_ORDER.get(p.priority, 0), p.created_at),
        )

    def _step_route(
        self,
        now_sec: int,
        links,
        sat_graph,
        sat_positions,
        gs_positions,
        effects: EventEffects,
        telemetry: StepTelemetry,
    ) -> None:
        satellites = [sat.id for sat in self.scenario.satellites if sat.id not in effects.sat_down]
        ground_stations = [gs for gs in self.scenario.ground_stations if gs.id not in effects.gs_down and gs.available]

        buffer_free_ratio: dict[str, float] = {}
        for sat in self.scenario.satellites:
            max_mb = self.buffer_manager.max_buffer_mb[sat.id]
            used_mb = self.buffer_manager.current_usage_mb(sat.id)
            free_ratio = max(0.0, min(1.0, (max_mb - used_mb) / max_mb if max_mb > 0 else 0.0))
            buffer_free_ratio[sat.id] = free_ratio

        gateways = select_gateways(
            satellites=satellites,
            links=links,
            sat_graph=sat_graph,
            sat_positions=sat_positions,
            gs_positions=gs_positions,
            ground_stations=ground_stations,
            buffer_free_ratio=buffer_free_ratio,
        ) if self.policy == "topology_gateway" else set()

        context = RoutingContext(
            policy=self.policy,
            sat_positions=sat_positions,
            gs_positions=gs_positions,
            links=links,
            sat_graph=sat_graph,
            satellites=satellites,
            ground_stations=ground_stations,
            buffer_free_ratio=buffer_free_ratio,
            gateways=gateways,
        )

        incoming: dict[str, list[Packet]] = defaultdict(list)
        delivered_this_step: list[Packet] = []

        for sat_id in satellites:
            current_packets = self._sort_buffer(sat_id)
            for packet in current_packets:
                decision = route_packet(packet, sat_id, context)
                self.routing_decisions.append(decision)
                if decision.to_node is None:
                    continue

                target = decision.to_node
                link = self._find_link(links, sat_id, target)
                if not link or link.residual_mb_step < packet.size_mb:
                    continue

                removed = self.buffer_manager.remove_packet(sat_id, packet.id)
                if removed is None:
                    continue

                link.residual_mb_step -= removed.size_mb
                link.used_mb_step += removed.size_mb
                removed.hop_count += 1
                removed.current_node_id = target
                removed.path.append(target)

                if target.startswith("GS-"):
                    removed.delivered_at = now_sec
                    delivered_this_step.append(removed)
                    telemetry.packets_delivered_step += 1
                else:
                    incoming[target].append(removed)

        for sat_id, packets in incoming.items():
            for packet in packets:
                accepted = self.buffer_manager.add_packet(sat_id, packet)
                if not accepted:
                    self.dropped_packets.append(packet)
                    telemetry.packets_dropped_step += 1

        self.delivered_packets.extend(delivered_this_step)

    def run(self) -> SimulationResult:
        logger.info("Avvio simulazione scenario=%s policy=%s", self.scenario.name, self.policy)
        state = self._initial_state()
        total_steps = int((self.scenario.duration_minutes * 60) / self.scenario.time_step_seconds)

        for step_idx in range(total_steps):
            now_sec = step_idx * self.scenario.time_step_seconds
            telemetry = StepTelemetry(time_seconds=now_sec)
            effects = self._apply_events(state, now_sec)

            links, sat_positions, gs_positions = build_links(
                satellites=self.scenario.satellites,
                ground_stations=self.scenario.ground_stations,
                link_model=self.scenario.link_model,
                time_seconds=now_sec,
                step_seconds=self.scenario.time_step_seconds,
                rng=self.rng,
                sat_down=effects.sat_down,
                gs_down=effects.gs_down,
                jamming_factor=effects.jamming_factor,
            )
            sat_graph = build_satellite_graph(links)

            self._generate_traffic(now_sec, effects, telemetry)

            expired = self.buffer_manager.expire_packets(now_sec)
            telemetry.packets_expired_step += len(expired)
            self.expired_packets.extend(expired)

            self._step_route(
                now_sec,
                links,
                sat_graph,
                sat_positions,
                gs_positions,
                effects,
                telemetry,
            )

            # Enforce direct-only mode: if store-and-forward is disabled, drop any packet
            # that was not delivered in the same step it was generated (created_at < now_sec).
            # Note: allow_store_and_forward=false means "no carry-over across steps"
            # (the packet may still transit through the buffer within one step), not
            # "absolutely no buffer". The direct policy always sets this to False.
            if not self._allow_store_and_forward:
                for sat in self.scenario.satellites:
                    if sat.id in effects.sat_down:
                        continue
                    stale = [
                        p for p in self.buffer_manager.buffers[sat.id]
                        if p.created_at < now_sec
                    ]
                    for pkt in stale:
                        removed = self.buffer_manager.remove_packet(sat.id, pkt.id)
                        if removed is not None:
                            self.dropped_packets.append(removed)
                            telemetry.packets_dropped_step += 1

            telemetry.buffered_total_step = len(self.buffer_manager.all_buffered_packets())
            self.timeline.append(telemetry)

            for sat in self.scenario.satellites:
                usage_ratio = self.buffer_manager.current_usage_mb(sat.id) / max(1e-9, sat.buffer_mb)
                self.buffer_util_acc[sat.id] += min(1.0, max(0.0, usage_ratio))

            gs_capacity_total_step = defaultdict(float)
            gs_used_total_step = defaultdict(float)
            for link in links:
                if not link.available:
                    continue
                self.links_timeline.append(
                    {
                        "time_seconds": now_sec,
                        "node_a": link.node_a,
                        "node_b": link.node_b,
                        "kind": link.kind,
                        "capacity_mbps": link.capacity_mbps,
                        "used_mb_step": link.used_mb_step,
                        "distance_km": link.distance_km,
                    }
                )
                if link.kind == "sat_ground":
                    gs_id = link.node_b if link.node_b.startswith("GS-") else link.node_a
                    gs_capacity_total_step[gs_id] += link.capacity_mbps * self.scenario.time_step_seconds / 8.0
                    gs_used_total_step[gs_id] += link.used_mb_step

            for gs in self.scenario.ground_stations:
                cap = gs_capacity_total_step.get(gs.id, 0.0)
                used = gs_used_total_step.get(gs.id, 0.0)
                util = (used / cap) if cap > 0 else 0.0
                self.gs_util_acc[gs.id] += min(1.0, max(0.0, util))

        all_packets = self.generated_packets[:]
        all_packets.extend(self.delivered_packets)
        all_packets.extend(self.expired_packets)

        summary = build_metrics_summary(
            scenario=self.scenario,
            policy=self.policy,
            generated_packets=self.generated_packets,
            delivered_packets=self.delivered_packets,
            expired_packets=self.expired_packets,
            dropped_packets=self.dropped_packets,
            buffered_packets=self.buffer_manager.all_buffered_packets(),
            buffer_util_acc=self.buffer_util_acc,
            gs_util_acc=self.gs_util_acc,
            steps=max(1, total_steps),
            timeline=self.timeline,
        )

        logger.info(
            "Fine simulazione scenario=%s policy=%s pdr=%.3f delivered=%s generated=%s",
            self.scenario.name,
            self.policy,
            summary.packet_delivery_ratio,
            summary.packets_delivered,
            summary.packets_generated,
        )

        return SimulationResult(
            scenario_name=self.scenario.name,
            policy=self.policy,
            summary=summary,
            timeline=self.timeline,
            packets=list({packet.id: packet for packet in all_packets}.values()),
            links_timeline=self.links_timeline,
            routing_decisions=self.routing_decisions,
        )


def run_simulation(scenario: Scenario, policy_override: str | None = None) -> SimulationResult:
    return Simulator(scenario=scenario, policy_override=policy_override).run()
