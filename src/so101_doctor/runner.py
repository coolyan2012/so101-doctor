# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Run every check and build one report."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from so101_doctor import __version__
from so101_doctor.checks.calibration import check_calibration, load_arm_file, resolve_arm, canonical_relative
from so101_doctor.checks.cameras import check_cameras
from so101_doctor.checks.dataset import check_dataset, load_dataset
from so101_doctor.checks.environment import check_environment
from so101_doctor.checks.ports import check_ports
from so101_doctor.checks.servo import check_servo_bus
from so101_doctor.checks.training import check_training
from so101_doctor.constants import DISCLAIMER, TOOL_NAME
from so101_doctor.hardware.collect import (
    collect_cameras,
    collect_environment,
    collect_ports,
    collect_servo_scan,
    collect_training,
)
from so101_doctor.mockdata import (
    mock_arm,
    mock_cameras,
    mock_dataset,
    mock_environment,
    mock_ports,
    mock_servo,
    mock_training,
)
from so101_doctor.models import Report


@dataclass
class DoctorConfig:
    mock: bool = False
    scenario: str = "healthy"
    output_dir: Path = Path("so101-doctor-out")
    ports: list[str] | None = None
    probe_servos: bool = False
    probe_cameras: bool = False
    calibration_root: Path | None = None
    leader_id: str = "leader"
    follower_id: str = "follower"
    leader_calibration: Path | None = None
    follower_calibration: Path | None = None
    dataset: Path | None = None
    sync_reads: int = 10
    disk_path: Path | None = None
    command: list[str] | None = None


def run(config: DoctorConfig) -> Report:
    simulated = config.mock
    if config.mock:
        environment = mock_environment(config.scenario)
        ports = mock_ports(config.scenario)
        servo = mock_servo(config.scenario)
        leader = mock_arm("leader", config.leader_id, config.scenario)
        follower = mock_arm("follower", config.follower_id, config.scenario)
        cameras = mock_cameras(config.scenario)
        fps_measured = True
        dataset = mock_dataset(config.scenario)
        training = mock_training(config.scenario)
        mode = f"mock:{config.scenario}"
    else:
        environment = collect_environment()
        ports = collect_ports()
        probe_ports = list(config.ports or [])
        if config.probe_servos and not probe_ports:
            probe_ports = [port.device for port in ports if port.usb_serial]
        servo = collect_servo_scan(probe_ports, attempts=config.sync_reads, probe=config.probe_servos)
        leader, follower = _load_real_calibrations(config)
        cameras, fps_measured = collect_cameras(probe=config.probe_cameras)
        dataset = load_dataset(config.dataset) if config.dataset else None
        training = collect_training(config.disk_path or Path.cwd())
        mode = "live-machine"

    checks = [
        check_environment(environment, simulated=simulated),
        check_ports(ports, simulated=simulated),
        check_servo_bus(servo, simulated=simulated),
        check_calibration(leader, follower, simulated=simulated),
        check_cameras(cameras, simulated=simulated, fps_measured=fps_measured),
        check_dataset(dataset, simulated=simulated),
        check_training(training, simulated=simulated),
    ]
    hardware_validation = (
        "not performed (mock fixtures)"
        if simulated
        else "not performed — this build has not been run on an SO-101 arm"
    )
    return Report(
        tool=TOOL_NAME,
        version=__version__,
        mode=mode,
        simulated=simulated,
        hardware_validation=hardware_validation,
        disclaimer=DISCLAIMER,
        generated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        checks=checks,
        command=list(config.command or []),
    )


def _load_real_calibrations(config: DoctorConfig):
    root = config.calibration_root or _default_calibration_root()
    if config.leader_calibration:
        leader = load_arm_file(
            config.leader_calibration,
            role="leader",
            robot_id=config.leader_id,
            path_kind="explicit",
            canonical_path=str(root / canonical_relative("leader", config.leader_id)),
        )
    else:
        leader = resolve_arm(root, "leader", config.leader_id)
    if config.follower_calibration:
        follower = load_arm_file(
            config.follower_calibration,
            role="follower",
            robot_id=config.follower_id,
            path_kind="explicit",
            canonical_path=str(root / canonical_relative("follower", config.follower_id)),
        )
    else:
        follower = resolve_arm(root, "follower", config.follower_id)
    return leader, follower


def _default_calibration_root() -> Path:
    import os

    override = os.environ.get("HF_LEROBOT_CALIBRATION")
    if override:
        return Path(override).expanduser()
    hf_home = os.environ.get("HF_HOME", str(Path.home() / ".cache" / "huggingface"))
    hf_lerobot_home = os.environ.get("HF_LEROBOT_HOME", str(Path(hf_home) / "lerobot"))
    return Path(hf_lerobot_home).expanduser() / "calibration"
