# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0

from so101_doctor.checks.servo import select_baud_scan
from so101_doctor.constants import EXPECTED_SERVO_IDS
from so101_doctor.hardware.feetech import (
    build_packet,
    build_status,
    parse_status_packets,
    ping_packet,
    scan_bus,
)
from so101_doctor.models import ServoScan


class Scripted:
    def __init__(self, reads: list[bytes], baud: int = 1_000_000) -> None:
        self._reads = list(reads)
        self.writes: list[bytes] = []
        self.baud_rate = baud
        self.port = "/dev/ttyACM0"

    def write(self, data: bytes) -> None:
        self.writes.append(data)

    def read(self, size: int) -> bytes:
        if not self._reads:
            return b""
        return self._reads.pop(0)[:size]

    def reset_input(self) -> None:
        return None


def test_ping_packet_checksum() -> None:
    packet = build_packet(1, 0x01)
    assert packet == bytes((0xFF, 0xFF, 0x01, 0x02, 0x01, 0xFB))
    assert ping_packet()[2] == 0xFE


def test_parse_position_status() -> None:
    packet = build_status(1, 0, bytes((0x00, 0x08)))
    assert packet == bytes((0xFF, 0xFF, 0x01, 0x04, 0x00, 0x00, 0x08, 0xF2))
    parsed, errors = parse_status_packets(packet)
    assert errors == 0
    assert parsed[0].servo_id == 1
    assert parsed[0].params == bytes((0x00, 0x08))


def test_bad_checksum_is_counted() -> None:
    packet = bytearray(build_status(2, 0, b""))
    packet[-1] ^= 0xFF
    parsed, errors = parse_status_packets(bytes(packet))
    assert parsed == []
    assert errors == 1


def test_scan_bus_clean_sample() -> None:
    ping = b"".join(build_status(servo_id, 0, b"") for servo_id in EXPECTED_SERVO_IDS)
    sample = b"".join(build_status(servo_id, 0, bytes((0x00, 0x08))) for servo_id in EXPECTED_SERVO_IDS)
    transport = Scripted([ping, sample, sample])
    scan = scan_bus(transport, attempts=2)
    assert scan.opened
    assert scan.ids_present == list(EXPECTED_SERVO_IDS)
    assert scan.sync_reads == 2
    assert scan.sync_read_failures == 0
    assert scan.read_errors == 0
    assert scan.baud_rate == 1_000_000
    assert "needs" not in scan.notes[0].lower() or "not been confirmed" in scan.notes[0]


def test_scan_bus_duplicate_and_missing_reply() -> None:
    ping = build_status(1, 0, b"") + build_status(1, 0, b"") + build_status(2, 0, b"")
    empty = b""
    transport = Scripted([ping, empty], baud=115_200)
    scan = scan_bus(transport, attempts=1, expected_ids=(1, 2, 3))
    assert scan.ids_present == [1, 1, 2]
    assert scan.sync_read_failures == 1
    assert scan.baud_rate == 115_200


def test_select_baud_prefers_a_reply() -> None:
    silent = ServoScan("/dev/ttyACM0", 1_000_000, [], [1], 1, 1, 0, True)
    heard = ServoScan("/dev/ttyACM0", 115_200, [1, 2, 3, 4, 5, 6], [1], 1, 0, 0, True)
    assert select_baud_scan([silent, heard]) is heard
    assert select_baud_scan([silent]) is silent
