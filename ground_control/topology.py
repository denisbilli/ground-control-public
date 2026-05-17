from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Iterable

import networkx as nx

from ground_control.models import GroundStation, Link, LinkModel, Satellite

EARTH_RADIUS_KM = 6371.0
LEO_ALTITUDE_KM = 550.0


@dataclass(slots=True)
class Position:
    x: float
    y: float
    z: float


def distance_km(a: Position, b: Position) -> float:
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


def projected_ground_distance_km(sat_pos: Position, gs_pos: Position) -> float:
    sat_norm = math.sqrt(sat_pos.x**2 + sat_pos.y**2 + sat_pos.z**2)
    gs_norm = math.sqrt(gs_pos.x**2 + gs_pos.y**2 + gs_pos.z**2)
    if sat_norm <= 0 or gs_norm <= 0:
        return float("inf")

    sx = sat_pos.x / sat_norm
    sy = sat_pos.y / sat_norm
    sz = sat_pos.z / sat_norm
    gx = gs_pos.x / gs_norm
    gy = gs_pos.y / gs_norm
    gz = gs_pos.z / gs_norm

    dot = max(-1.0, min(1.0, sx * gx + sy * gy + sz * gz))
    central_angle = math.acos(dot)
    return EARTH_RADIUS_KM * central_angle


def satellite_position(sat: Satellite, time_seconds: int) -> Position:
    radius = EARTH_RADIUS_KM + LEO_ALTITUDE_KM
    phase_rad = math.radians(sat.initial_phase_deg)
    raan = sat.plane * (math.pi / 6.0)
    inclination = math.radians(53.0)
    omega = 2.0 * math.pi / (95.0 * 60.0)
    theta = phase_rad + omega * time_seconds
    x = radius * (
        math.cos(raan) * math.cos(theta)
        - math.sin(raan) * math.sin(theta) * math.cos(inclination)
    )
    y = radius * (
        math.sin(raan) * math.cos(theta)
        + math.cos(raan) * math.sin(theta) * math.cos(inclination)
    )
    z = radius * (math.sin(theta) * math.sin(inclination))
    return Position(x=x, y=y, z=z)


def ground_position(gs: GroundStation) -> Position:
    lat = math.radians(gs.lat)
    lon = math.radians(gs.lon)
    x = EARTH_RADIUS_KM * math.cos(lat) * math.cos(lon)
    y = EARTH_RADIUS_KM * math.cos(lat) * math.sin(lon)
    z = EARTH_RADIUS_KM * math.sin(lat)
    return Position(x=x, y=y, z=z)


def _select_degree_limited_links(
    satellites: list[Satellite],
    positions: dict[str, Position],
    range_km: float,
    capacity_mbps: float,
    max_degree: int,
    kind: str,
) -> list[Link]:
    candidates: list[tuple[float, str, str]] = []
    for idx, left in enumerate(satellites):
        for right in satellites[idx + 1 :]:
            dist = distance_km(positions[left.id], positions[right.id])
            if dist <= range_km:
                candidates.append((dist, left.id, right.id))

    candidates.sort(key=lambda t: t[0])
    degree: dict[str, int] = {sat.id: 0 for sat in satellites}
    links: list[Link] = []

    for dist, left_id, right_id in candidates:
        if degree[left_id] >= max_degree or degree[right_id] >= max_degree:
            continue
        links.append(
            Link(
                node_a=left_id,
                node_b=right_id,
                kind=kind,
                capacity_mbps=capacity_mbps,
                distance_km=dist,
            )
        )
        degree[left_id] += 1
        degree[right_id] += 1
    return links


def build_links(
    satellites: list[Satellite],
    ground_stations: list[GroundStation],
    link_model: LinkModel,
    time_seconds: int,
    step_seconds: int,
    rng: random.Random,
    sat_down: set[str] | None = None,
    gs_down: set[str] | None = None,
    jamming_factor: float = 1.0,
) -> tuple[list[Link], dict[str, Position], dict[str, Position]]:
    sat_down = sat_down or set()
    gs_down = gs_down or set()
    active_sats = [s for s in satellites if s.id not in sat_down]
    active_gs = [g for g in ground_stations if g.id not in gs_down and g.available]

    sat_positions = {sat.id: satellite_position(sat, time_seconds) for sat in satellites}
    gs_positions = {gs.id: ground_position(gs) for gs in ground_stations}

    rf_links = _select_degree_limited_links(
        active_sats,
        sat_positions,
        link_model.rf_isl_range_km,
        link_model.rf_capacity_mbps * jamming_factor,
        link_model.max_rf_degree,
        "rf_isl",
    )
    laser_links = _select_degree_limited_links(
        active_sats,
        sat_positions,
        link_model.laser_isl_range_km,
        link_model.laser_capacity_mbps * jamming_factor,
        link_model.max_laser_degree,
        "laser_isl",
    )

    sat_ground_links: list[Link] = []
    for sat in active_sats:
        sat_pos = sat_positions[sat.id]
        for gs in active_gs:
            dist = projected_ground_distance_km(sat_pos, gs_positions[gs.id])
            if dist <= link_model.sat_ground_range_km:
                sat_ground_links.append(
                    Link(
                        node_a=sat.id,
                        node_b=gs.id,
                        kind="sat_ground",
                        capacity_mbps=gs.capacity_mbps * jamming_factor,
                        distance_km=dist,
                    )
                )

    all_links = rf_links + laser_links + sat_ground_links
    for link in all_links:
        if rng.random() < link_model.link_failure_probability:
            link.available = False
            link.capacity_mbps = 0.0
        mb_step = link.capacity_mbps * step_seconds / 8.0
        link.residual_mb_step = mb_step

    return all_links, sat_positions, gs_positions


def build_satellite_graph(links: Iterable[Link]) -> nx.Graph:
    graph = nx.Graph()
    for link in links:
        if not link.available:
            continue
        if link.kind not in {"rf_isl", "laser_isl"}:
            continue
        weight = max(0.0001, link.distance_km)
        graph.add_edge(link.node_a, link.node_b, weight=weight, capacity_mbps=link.capacity_mbps)
    return graph
