# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Shared result and snapshot types. Snapshots are plain data so checks stay pure."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Status(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


_RANK = {Status.PASS: 0, Status.WARN: 1, Status.FAIL: 2}


def worst_status(statuses: list[Status]) -> Status:
    if not statuses:
        return Status.PASS
    return max(statuses, key=lambda status: _RANK[status])


@dataclass
class Finding:
    status: Status
    message: str
    fix_hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "message": self.message,
            "fix_hint": self.fix_hint,
        }


@dataclass
class CheckResult:
    id: str
    title: str
    status: Status
    summary: str
    findings: list[Finding]
    evidence: dict[str, Any] = field(default_factory=dict)
    needs_real_hardware_validation: bool = False
    simulated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status.value,
            "summary": self.summary,
            "findings": [finding.to_dict() for finding in self.findings],
            "evidence": self.evidence,
            "needs_real_hardware_validation": self.needs_real_hardware_validation,
            "simulated": self.simulated,
            "fix_hint": self.fix_hint,
        }

    @property
    def fix_hint(self) -> str | None:
        hints = [finding.fix_hint for finding in self.findings if finding.fix_hint]
        if not hints:
            return None
        # Failures first, then warnings, without duplicating identical lines.
        ordered = sorted(
            zip(self.findings, hints),
            key=lambda pair: _RANK[pair[0].status],
            reverse=True,
        )
        seen: list[str] = []
        for _finding, hint in ordered:
            if hint not in seen:
                seen.append(hint)
        return " ".join(seen)


def result_from_findings(
    *,
    check_id: str,
    title: str,
    findings: list[Finding],
    evidence: dict[str, Any] | None = None,
    needs_real_hardware_validation: bool = False,
    simulated: bool = False,
    pass_summary: str,
) -> CheckResult:
    status = worst_status([finding.status for finding in findings])
    if status is Status.PASS:
        summary = pass_summary
    else:
        headline = next(finding.message for finding in findings if finding.status is status)
        summary = headline
    if not findings:
        findings = [Finding(Status.PASS, pass_summary)]
    return CheckResult(
        id=check_id,
        title=title,
        status=status,
        summary=summary,
        findings=findings,
        evidence=evidence or {},
        needs_real_hardware_validation=needs_real_hardware_validation,
        simulated=simulated,
    )


@dataclass
class EnvironmentSnapshot:
    python: str
    lerobot: str | None
    torch: str | None
    cuda_available: bool | None
    cuda_version: str | None
    ffmpeg: str | None
    opencv: str | None


@dataclass
class SerialPortInfo:
    device: str
    description: str
    hwid: str
    by_id: str | None
    accessible: bool
    dialout_member: bool | None
    usb_serial: bool = True


@dataclass
class ServoScan:
    port: str
    baud_rate: int
    ids_present: list[int]
    expected_ids: list[int]
    sync_reads: int
    sync_read_failures: int
    read_errors: int
    opened: bool
    notes: list[str] = field(default_factory=list)

    @property
    def failure_rate(self) -> float:
        if self.sync_reads <= 0:
            return 0.0
        return self.sync_read_failures / self.sync_reads


@dataclass
class JointCalibration:
    name: str
    motor_id: int | None
    drive_mode: int | None
    homing_offset: int | None
    range_min: int | None
    range_max: int | None
    parse_error: str | None = None


@dataclass
class ArmCalibration:
    role: str
    robot_id: str
    path: str | None
    canonical_path: str
    path_kind: str
    joints: dict[str, JointCalibration]
    parse_error: str | None = None


@dataclass
class CameraInfo:
    name: str
    device: str
    width: int
    height: int
    requested_fps: float | None
    actual_fps: float | None
    pixel_format: str
    usb_speed: str
    hub_id: str


@dataclass
class EpisodeFrames:
    episode_index: int
    timestamps: list[float]


@dataclass
class DatasetView:
    root: str
    codebase_version: str | None
    fps: int | None
    total_frames: int | None
    total_episodes: int | None
    video_keys: list[str]
    missing_videos: list[str]
    present_videos: list[str]
    video_fps: dict[str, float | None]
    episodes: list[EpisodeFrames] | None
    row_count: int | None
    load_error: str | None = None
    row_checks_skipped: str | None = None


@dataclass
class TrainingSnapshot:
    gpu_name: str | None
    vram_mib: int | None
    disk_free_bytes: int
    disk_path: str
    cuda_available: bool


@dataclass
class Report:
    tool: str
    version: str
    mode: str
    simulated: bool
    hardware_validation: str
    disclaimer: str
    generated_at: str
    checks: list[CheckResult]
    command: list[str] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        counts = {"pass": 0, "warn": 0, "fail": 0}
        for check in self.checks:
            counts[check.status.value] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "version": self.version,
            "mode": self.mode,
            "simulated": self.simulated,
            "hardware_validation": self.hardware_validation,
            "disclaimer": self.disclaimer,
            "generated_at": self.generated_at,
            "command": self.command,
            "summary": self.counts,
            "checks": [check.to_dict() for check in self.checks],
        }


def report_from_dict(payload: dict[str, Any]) -> Report:
    checks: list[CheckResult] = []
    for raw in payload.get("checks", []):
        findings = [
            Finding(
                status=Status(item["status"]),
                message=item["message"],
                fix_hint=item.get("fix_hint"),
            )
            for item in raw.get("findings", [])
        ]
        checks.append(
            CheckResult(
                id=raw["id"],
                title=raw["title"],
                status=Status(raw["status"]),
                summary=raw["summary"],
                findings=findings,
                evidence=raw.get("evidence") or {},
                needs_real_hardware_validation=bool(raw.get("needs_real_hardware_validation")),
                simulated=bool(raw.get("simulated")),
            )
        )
    return Report(
        tool=payload["tool"],
        version=payload["version"],
        mode=payload["mode"],
        simulated=bool(payload["simulated"]),
        hardware_validation=payload["hardware_validation"],
        disclaimer=payload["disclaimer"],
        generated_at=payload["generated_at"],
        checks=checks,
        command=list(payload.get("command") or []),
    )


def snapshot_evidence(snapshot: Any) -> dict[str, Any]:
    """JSON-ready view of a dataclass snapshot."""
    if hasattr(snapshot, "__dataclass_fields__"):
        return _jsonify(asdict(snapshot))
    return {}


def _jsonify(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonify(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonify(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    return value
