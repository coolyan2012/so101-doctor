# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Read-only Feetech STS packet codec and a sync-read sampler.

The packet layout is the public STS/SMS protocol (header 0xFF 0xFF, length,
instruction, checksum). Present_Position address 56 is the STS3215 control
table value. Nothing in this module has been run against a servo. Callers
must label results as needing real-hardware validation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from so101_doctor.constants import (
    EXPECTED_SERVO_IDS,
    STS_BROADCAST_ID,
    STS_PING,
    STS_PRESENT_POSITION_ADDR,
    STS_PRESENT_POSITION_LEN,
    STS_SYNC_READ,
)
from so101_doctor.models import ServoScan


class Transport(Protocol):
    baud_rate: int

    def write(self, data: bytes) -> None: ...

    def read(self, size: int) -> bytes: ...

    def reset_input(self) -> None: ...


@dataclass
class StatusPacket:
    servo_id: int
    error: int
    params: bytes


def checksum(body: bytes) -> int:
    return (~sum(body)) & 0xFF


def build_packet(servo_id: int, instruction: int, params: bytes = b"") -> bytes:
    length = len(params) + 2
    body = bytes((servo_id, length, instruction)) + params
    return bytes((0xFF, 0xFF)) + body + bytes((checksum(body),))


def build_status(servo_id: int, error: int, params: bytes = b"") -> bytes:
    """Test helper: a status packet this parser accepts."""
    length = len(params) + 2
    body = bytes((servo_id, length, error)) + params
    return bytes((0xFF, 0xFF)) + body + bytes((checksum(body),))


def parse_status_packets(buffer: bytes) -> tuple[list[StatusPacket], int]:
    """Walk a byte buffer. Returns valid packets and a checksum-failure count."""
    packets: list[StatusPacket] = []
    errors = 0
    index = 0
    while index + 4 <= len(buffer):
        if buffer[index] != 0xFF or buffer[index + 1] != 0xFF:
            index += 1
            continue
        if index + 2 < len(buffer) and buffer[index + 2] == 0xFF:
            index += 1
            continue
        servo_id = buffer[index + 2]
        length = buffer[index + 3]
        frame_end = index + 4 + length
        if length < 2 or frame_end > len(buffer):
            index += 2
            continue
        frame = buffer[index + 2 : frame_end - 1]
        received = buffer[frame_end - 1]
        if checksum(frame) != received:
            errors += 1
            index += 2
            continue
        error = buffer[index + 4]
        params = buffer[index + 5 : frame_end - 1]
        packets.append(StatusPacket(servo_id=servo_id, error=error, params=params))
        index = frame_end
    return packets, errors


def ping_packet() -> bytes:
    return build_packet(STS_BROADCAST_ID, STS_PING)


def sync_read_packet(servo_ids: list[int]) -> bytes:
    params = bytes((STS_PRESENT_POSITION_ADDR, STS_PRESENT_POSITION_LEN, *servo_ids))
    return build_packet(STS_BROADCAST_ID, STS_SYNC_READ, params)


def scan_bus(
    transport: Transport,
    *,
    attempts: int = 10,
    expected_ids: tuple[int, ...] | list[int] = EXPECTED_SERVO_IDS,
) -> ServoScan:
    """Ping, then sample sync-read. Read-only. Unvalidated on hardware."""
    ping_buffer = _transact(transport, ping_packet())
    ping_packets, ping_errors = parse_status_packets(ping_buffer)
    ids_present = [packet.servo_id for packet in ping_packets if packet.error == 0]
    targets = list(expected_ids)
    failures = 0
    read_errors = ping_errors
    for _ in range(attempts):
        buffer = _transact(transport, sync_read_packet(targets))
        packets, errors = parse_status_packets(buffer)
        read_errors += errors
        answered = {
            packet.servo_id
            for packet in packets
            if packet.error == 0 and len(packet.params) >= STS_PRESENT_POSITION_LEN
        }
        if any(servo_id not in answered for servo_id in targets):
            failures += 1
    notes = [
        "Read-only STS ping and Present_Position sync-read. "
        "Register address 56 has not been confirmed on an SO-101 arm."
    ]
    return ServoScan(
        port=getattr(transport, "port", "transport"),
        baud_rate=int(getattr(transport, "baud_rate", 0) or 0),
        ids_present=ids_present,
        expected_ids=list(expected_ids),
        sync_reads=attempts,
        sync_read_failures=failures,
        read_errors=read_errors,
        opened=True,
        notes=notes,
    )


def _transact(transport: Transport, packet: bytes) -> bytes:
    transport.reset_input()
    transport.write(packet)
    return transport.read(256)
