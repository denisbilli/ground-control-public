from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import networkx as nx

from ground_control.models import GroundStation, Link, Packet, RoutingDecision
from ground_control.topology import Position, distance_km


@dataclass(slots=True)
class RoutingContext:
    policy: str
    sat_positions: dict[str, Position]
    gs_positions: dict[str, Position]
    links: list[Link]
    sat_graph: nx.Graph
    satellites: list[str]
    ground_stations: list[GroundStation]
    buffer_free_ratio: dict[str, float]
    gateways: set[str]


def _adjacency(links: Iterable[Link]) -> dict[str, list[Link]]:
    adj: dict[str, list[Link]] = {}
    for link in links:
        if not link.available:
            continue
        adj.setdefault(link.node_a, []).append(link)
        adj.setdefault(link.node_b, []).append(link)
    return adj


def _other_end(link: Link, current: str) -> str:
    return link.node_b if link.node_a == current else link.node_a


def select_gateways(
    satellites: list[str],
    links: list[Link],
    sat_graph: nx.Graph,
    sat_positions: dict[str, Position],
    gs_positions: dict[str, Position],
    ground_stations: list[GroundStation],
    buffer_free_ratio: dict[str, float],
) -> set[str]:
    visible_score: dict[str, float] = {sat_id: 0.0 for sat_id in satellites}
    capacity_score: dict[str, float] = {sat_id: 0.0 for sat_id in satellites}

    for link in links:
        if not link.available:
            continue
        if link.kind == "sat_ground":
            visible_score[link.node_a] += 1.0
            capacity_score[link.node_a] += link.capacity_mbps
        elif link.kind in {"rf_isl", "laser_isl"}:
            capacity_score[link.node_a] += link.capacity_mbps
            capacity_score[link.node_b] += link.capacity_mbps

    centrality = nx.degree_centrality(sat_graph) if sat_graph.number_of_nodes() > 0 else {}
    scored: list[tuple[float, str]] = []
    for sat_id in satellites:
        score = (
            0.40 * visible_score.get(sat_id, 0.0)
            + 0.25 * centrality.get(sat_id, 0.0)
            + 0.20 * buffer_free_ratio.get(sat_id, 0.0)
            + 0.15 * capacity_score.get(sat_id, 0.0) / 1000.0
        )
        if ground_stations:
            nearest_gs = min(
                distance_km(sat_positions[sat_id], gs_positions[gs.id]) for gs in ground_stations
            )
            score += 0.10 / max(1.0, nearest_gs)
        scored.append((score, sat_id))

    scored.sort(reverse=True)
    gateway_count = max(1, len(satellites) // 6)
    return {sat_id for _, sat_id in scored[:gateway_count]}


def route_packet(packet: Packet, sat_id: str, ctx: RoutingContext) -> RoutingDecision:
    """Route a single packet from *sat_id* given the current link snapshot.

    Policy semantics
    ----------------
    ``direct``
        Wait for a direct satellite→ground-station link. The packet is buffered
        on the originating satellite until a GS contact opens. No ISL
        forwarding. Setting ``allow_store_and_forward=false`` in the routing
        config creates a true *no-buffer* baseline: packets that are not
        delivered in the same step they were generated are dropped by the
        simulator post-routing cleanup.

    ``dtn``
        Same behaviour as ``direct`` in the current MVP (GS-only forwarding,
        no ISL hop). The semantic distinction — i.e. DTN multi-hop with
        Interplanetary Overlay Protocol store-and-carry — is reserved for a
        future release that implements full ISL DTN routing.

    ``greedy_mesh``
        Greedy geographic forwarding via ISL: at each step the packet is
        forwarded to whichever neighbour is geometrically closest to any GS,
        using link residual capacity as a tiebreaker.

    ``topology_gateway``
        Two-phase ISL forwarding: satellites elect gateways (high-degree,
        GS-visible nodes); every packet is first forwarded toward the nearest
        gateway, then the gateway delivers directly to the GS.
    """
    adj = _adjacency(ctx.links)
    sat_links = adj.get(sat_id, [])
    ground_links = [link for link in sat_links if link.kind == "sat_ground"]

    if ground_links:
        best_ground = max(ground_links, key=lambda l: l.residual_mb_step)
        if best_ground.residual_mb_step >= packet.size_mb:
            gs_id = _other_end(best_ground, sat_id)
            return RoutingDecision(packet.id, sat_id, gs_id, "direct_to_ground")

    if ctx.policy in {"direct", "dtn"}:
        return RoutingDecision(packet.id, sat_id, None, "wait_contact")

    neighbor_links = [link for link in sat_links if link.kind in {"rf_isl", "laser_isl"}]
    if not neighbor_links:
        return RoutingDecision(packet.id, sat_id, None, "no_isl_neighbor")

    if ctx.policy == "greedy_mesh":
        current_score = min(
            (
                distance_km(ctx.sat_positions[sat_id], ctx.gs_positions[gs.id])
                for gs in ctx.ground_stations
                if gs.id in ctx.gs_positions
            ),
            default=10e9,
        )
        candidates: list[tuple[float, str]] = []
        for link in neighbor_links:
            if link.residual_mb_step < packet.size_mb:
                continue
            neighbor = _other_end(link, sat_id)
            n_score = min(
                (
                    distance_km(ctx.sat_positions[neighbor], ctx.gs_positions[gs.id])
                    for gs in ctx.ground_stations
                    if gs.id in ctx.gs_positions
                ),
                default=10e9,
            )
            candidates.append((n_score, neighbor))
        if not candidates:
            return RoutingDecision(packet.id, sat_id, None, "capacity_exhausted")
        best_score, best_neighbor = min(candidates, key=lambda x: x[0])
        if best_score < current_score:
            return RoutingDecision(packet.id, sat_id, best_neighbor, "greedy_toward_ground")
        return RoutingDecision(packet.id, sat_id, None, "not_improving")

    if ctx.policy == "topology_gateway":
        if sat_id in ctx.gateways:
            return RoutingDecision(packet.id, sat_id, None, "gateway_wait_ground")

        reachable_gateways = [gw for gw in ctx.gateways if gw in ctx.sat_graph.nodes]
        if not reachable_gateways:
            return RoutingDecision(packet.id, sat_id, None, "no_gateway_reachable")

        best_path: list[str] | None = None
        for gateway in reachable_gateways:
            if sat_id not in ctx.sat_graph.nodes or gateway not in ctx.sat_graph.nodes:
                continue
            try:
                path = nx.shortest_path(ctx.sat_graph, sat_id, gateway, weight="weight")
            except nx.NetworkXNoPath:
                continue
            if best_path is None or len(path) < len(best_path):
                best_path = path

        if not best_path or len(best_path) < 2:
            return RoutingDecision(packet.id, sat_id, None, "no_path_to_gateway")

        next_hop = best_path[1]
        for link in neighbor_links:
            if _other_end(link, sat_id) == next_hop and link.residual_mb_step >= packet.size_mb:
                return RoutingDecision(packet.id, sat_id, next_hop, "toward_gateway")
        return RoutingDecision(packet.id, sat_id, None, "next_hop_capacity_exhausted")

    return RoutingDecision(packet.id, sat_id, None, "unknown_policy")
