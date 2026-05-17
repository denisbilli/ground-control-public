from __future__ import annotations

from collections import defaultdict

from ground_control.models import Packet, Satellite

# Paper-aligned priority vocabulary: command > telemetry > bulk.
# Use normalize_priority() when reading external strings (JSON scenario fields).
PRIORITY_ORDER = {
    "command": 3,
    "telemetry": 2,
    "bulk": 1,
}

# Legacy aliases accepted for backward compatibility with older scenario files.
_PRIORITY_ALIAS: dict[str, str] = {
    "critical": "command",
    "high": "telemetry",
    "normal": "bulk",
    "low": "bulk",
}


def normalize_priority(priority: str) -> str:
    """Return the canonical priority string (command/telemetry/bulk).

    Accepts both the paper vocabulary and the legacy critical/high/normal/low
    aliases so that old scenario JSON files continue to work without changes.
    Unknown strings are returned as-is and will simply not match any class metric.
    """
    return _PRIORITY_ALIAS.get(priority, priority)


class BufferManager:
    def __init__(self, satellites: list[Satellite]):
        self.max_buffer_mb = {sat.id: sat.buffer_mb for sat in satellites}
        self.buffers: dict[str, list[Packet]] = defaultdict(list)
        self.packets_dropped_buffer_full = 0

    def add_packet(self, sat_id: str, packet: Packet) -> bool:
        self.buffers[sat_id].append(packet)
        if self.current_usage_mb(sat_id) <= self.max_buffer_mb[sat_id]:
            return True

        self.buffers[sat_id].sort(
            key=lambda p: (PRIORITY_ORDER.get(p.priority, 0), p.created_at)
        )
        while self.current_usage_mb(sat_id) > self.max_buffer_mb[sat_id] and self.buffers[sat_id]:
            dropped = self.buffers[sat_id].pop(0)
            dropped.dropped_buffer_full = True
            self.packets_dropped_buffer_full += 1
            if dropped.id == packet.id:
                return False
        return True

    def remove_packet(self, sat_id: str, packet_id: str) -> Packet | None:
        for idx, packet in enumerate(self.buffers[sat_id]):
            if packet.id == packet_id:
                return self.buffers[sat_id].pop(idx)
        return None

    def current_usage_mb(self, sat_id: str) -> float:
        return sum(packet.size_mb for packet in self.buffers[sat_id])

    def expire_packets(self, now_seconds: int) -> list[Packet]:
        expired: list[Packet] = []
        for sat_id, packets in self.buffers.items():
            remaining: list[Packet] = []
            for packet in packets:
                if packet.is_expired(now_seconds):
                    packet.expired = True
                    expired.append(packet)
                else:
                    remaining.append(packet)
            self.buffers[sat_id] = remaining
        return expired

    def all_buffered_packets(self) -> list[Packet]:
        out: list[Packet] = []
        for packets in self.buffers.values():
            out.extend(packets)
        return out
