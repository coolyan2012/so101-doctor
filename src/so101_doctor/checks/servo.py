# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Servo ID, baud, and sync-read failure checks on a ServoScan snapshot."""

from __future__ import annotations

from so101_doctor.constants import EXPECTED_BAUD_RATE, EXPECTED_SERVO_IDS
from so101_doctor.models import CheckResult, Finding, ServoScan, Status, result_from_findings

_SYNC_FAIL_HINT = (
    "Seeed's SO-ARM101 guide for 'There is no status packet': check each servo LED, "
    "the short cable between joints 4 and 5, the power adapter (leader and follower supplies are easy to swap), "
    "then reconnect servos one at a time. LeRobot issue #1252 also tracked this to a cheap hub shared with cameras. "
    "LeRobot 0.7 already retries sync_read (num_read_retries=2 on the SO follower). "
    "Raise that only after power and wiring are confirmed. This probe itself needs real-hardware validation."
)
_BAUD_HINT = (
    f"LeRobot opens SerialMotorsBus at {EXPECTED_BAUD_RATE} baud. "
    "Run `lerobot-setup-motors` so every STS3215 on the bus uses that rate. "
    "This doctor only listens; it does not write IDs or baud rates."
)


def check_servo_bus(scan: ServoScan, *, simulated: bool = False) -> CheckResult:
    findings: list[Finding] = []
    if not scan.opened:
        note = scan.notes[0] if scan.notes else "The serial bus was not opened."
        findings.append(
            Finding(
                Status.WARN,
                note,
                "Rerun with --probe-servos and --port. Without an arm, use --mock. "
                "`lerobot-setup-motors` is the supported interactive ID and baud tool.",
            )
        )
    else:
        findings.extend(_id_findings(scan))
        findings.append(_baud_finding(scan))
        findings.append(_sync_finding(scan))

    evidence = {
        "port": scan.port,
        "baud_rate": scan.baud_rate,
        "ids_present": scan.ids_present,
        "expected_ids": scan.expected_ids or list(EXPECTED_SERVO_IDS),
        "sync_reads": scan.sync_reads,
        "sync_read_failures": scan.sync_read_failures,
        "failure_rate": round(scan.failure_rate, 4),
        "read_errors": scan.read_errors,
        "opened": scan.opened,
        "notes": scan.notes,
        "probe": "unvalidated read-only STS ping/sync-read; needs real-hardware validation",
    }
    unique = sorted(set(scan.ids_present))
    summary = (
        f"Bus {scan.port} at {scan.baud_rate} baud answered IDs {unique}; "
        f"sync-read failures {scan.sync_read_failures}/{scan.sync_reads}."
    )
    return result_from_findings(
        check_id="servo_bus",
        title="Servo bus scan",
        findings=findings,
        evidence=evidence,
        needs_real_hardware_validation=True,
        simulated=simulated,
        pass_summary=summary,
    )


def _id_findings(scan: ServoScan) -> list[Finding]:
    expected = list(scan.expected_ids or EXPECTED_SERVO_IDS)
    findings: list[Finding] = []
    duplicates = sorted({servo_id for servo_id in scan.ids_present if scan.ids_present.count(servo_id) > 1})
    present = set(scan.ids_present)
    missing = [servo_id for servo_id in expected if servo_id not in present]
    extra = sorted(present.difference(expected))
    if duplicates:
        findings.append(
            Finding(
                Status.FAIL,
                f"Duplicate servo ID(s) in the reply: {duplicates}. Two STS3215 boards answering the same ID corrupt sync-read.",
                "Power the bus with one servo connected and run `lerobot-setup-motors` so IDs are 1 through 6, one each. "
                "shoulder_pan=1, shoulder_lift=2, elbow_flex=3, wrist_flex=4, wrist_roll=5, gripper=6.",
            )
        )
    if missing:
        findings.append(
            Finding(
                Status.FAIL,
                f"Expected servo IDs {expected}; missing {missing}. Present: {sorted(present) or 'none'}.",
                "A dark LED usually means the cable from the previous servo is loose (Seeed). "
                "Confirm the arm is powered and that you opened the follower port, not the leader port.",
            )
        )
    if extra:
        findings.append(
            Finding(
                Status.WARN,
                f"Extra servo ID(s) {extra} answered beside the SO-101 map {expected}.",
                "Remove or re-address servos that are not part of this arm before recording.",
            )
        )
    if not duplicates and not missing:
        findings.append(
            Finding(
                Status.PASS,
                f"Servo IDs {sorted(present)} match the expected SO-101 map.",
            )
        )
    return findings


def _baud_finding(scan: ServoScan) -> Finding:
    if scan.baud_rate == EXPECTED_BAUD_RATE and scan.ids_present:
        return Finding(Status.PASS, f"Servos answered at {EXPECTED_BAUD_RATE} baud, which LeRobot opens by default.")
    if not scan.ids_present:
        return Finding(
            Status.FAIL,
            f"No servo answered at {scan.baud_rate} baud.",
            _BAUD_HINT + " Also confirm power. An empty ping is the same symptom as a wrong baud rate.",
        )
    return Finding(
        Status.FAIL,
        f"Servos answered at {scan.baud_rate} baud. LeRobot's default is {EXPECTED_BAUD_RATE}.",
        _BAUD_HINT,
    )


def _sync_finding(scan: ServoScan) -> Finding:
    if scan.sync_reads <= 0:
        return Finding(
            Status.WARN,
            "No sync-read samples were taken.",
            "Rerun the probe. A single ping cannot show the intermittent 'Incorrect status packet' failures.",
        )
    rate = scan.failure_rate
    detail = (
        f"sync-read failures {scan.sync_read_failures}/{scan.sync_reads} "
        f"({rate:.0%}), read errors {scan.read_errors}."
    )
    if rate == 0 and scan.read_errors == 0:
        return Finding(Status.PASS, f"Sync-read sample was clean: {detail}")
    if rate < 0.05:
        return Finding(
            Status.WARN,
            f"Occasional sync-read failures: {detail} LeRobot 0.7 retries these; a shared USB hub makes them worse.",
            _SYNC_FAIL_HINT,
        )
    return Finding(
        Status.FAIL,
        f"Sync-read failure rate is high: {detail}",
        _SYNC_FAIL_HINT,
    )


def select_baud_scan(scans: list[ServoScan]) -> ServoScan:
    """Prefer the first baud rate that got any reply. The caller tried 1_000_000 first."""
    if not scans:
        raise ValueError("select_baud_scan requires at least one scan")
    for scan in scans:
        if scan.ids_present:
            return scan
    return scans[0]
