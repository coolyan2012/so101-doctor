# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0

import json
from pathlib import Path

from so101_doctor.checks.calibration import check_calibration, resolve_arm
from so101_doctor.checks.cameras import check_cameras, estimate_bytes_per_second
from so101_doctor.checks.dataset import analyze_timestamps, check_dataset, load_dataset
from so101_doctor.checks.environment import check_environment
from so101_doctor.checks.ports import check_ports
from so101_doctor.checks.servo import check_servo_bus
from so101_doctor.checks.training import check_training
from so101_doctor.constants import SO_ARM_MOTORS
from so101_doctor.hardware.collect import parse_ffmpeg_version_line, parse_nvidia_smi_line
from so101_doctor.mockdata import (
    mock_arm,
    mock_cameras,
    mock_dataset,
    mock_environment,
    mock_ports,
    mock_servo,
    mock_training,
)
from so101_doctor.models import CameraInfo, EpisodeFrames, JointCalibration, SerialPortInfo, Status
from so101_doctor.versions import parse_version


def test_parse_version_ignores_local_label() -> None:
    assert parse_version("2.7.1+cu128") == (2, 7, 1)
    assert parse_ffmpeg_version_line("ffmpeg version 6.1.1 Copyright (c) 2000-2023") == "6.1.1"
    assert parse_nvidia_smi_line("NVIDIA GeForce RTX 3060, 12288") == ("NVIDIA GeForce RTX 3060", 12288)


def test_environment_statuses() -> None:
    healthy = check_environment(mock_environment("healthy"))
    assert healthy.status is Status.PASS
    assert healthy.needs_real_hardware_validation is False

    old = check_environment(mock_environment("issues"))
    assert old.status is Status.WARN
    text = " ".join(item.message for item in old.findings)
    assert "0.5.1" in text
    assert "3.10.18" in text
    assert "ffmpeg" in text


def test_ports_permission_and_pair() -> None:
    assert check_ports(mock_ports("healthy")).status is Status.PASS
    blocked = check_ports(mock_ports("issues"))
    assert blocked.status is Status.FAIL
    assert "dialout" in (blocked.fix_hint or "")
    assert blocked.needs_real_hardware_validation is True

    single = check_ports(
        [
            SerialPortInfo(
                device="/dev/ttyACM0",
                description="board",
                hwid="USB",
                by_id="/dev/serial/by-id/usb-board",
                accessible=True,
                dialout_member=True,
            )
        ]
    )
    assert single.status is Status.WARN
    assert "two ports" in single.summary


def test_servo_failure_rate_and_duplicates() -> None:
    assert check_servo_bus(mock_servo("healthy")).status is Status.PASS
    faulty = check_servo_bus(mock_servo("issues"), simulated=True)
    assert faulty.status is Status.FAIL
    assert faulty.simulated is True
    assert faulty.needs_real_hardware_validation is True
    blob = " ".join(item.message for item in faulty.findings)
    assert "Duplicate" in blob
    assert "115200" in blob or "115,200" in blob or "115200" in blob.replace(",", "")
    assert "missing" in blob
    assert faulty.evidence["failure_rate"] == 0.4


def test_calibration_healthy_and_wrist_mismatch() -> None:
    healthy = check_calibration(
        mock_arm("leader", "leader", "healthy"),
        mock_arm("follower", "follower", "healthy"),
    )
    assert healthy.status is Status.PASS
    assert healthy.needs_real_hardware_validation is True
    assert "not measured" in healthy.summary

    issues = check_calibration(
        mock_arm("leader", "leader", "issues"),
        mock_arm("follower", "follower", "issues"),
        simulated=True,
    )
    assert issues.status is Status.FAIL
    blob = " ".join(item.message for item in issues.findings)
    assert "legacy" in blob
    assert "3000" in blob
    assert "full-turn" in blob
    assert "motor id 9" in blob


def test_calibration_homing_gap_is_a_warning_not_a_proof() -> None:
    leader = mock_arm("leader", "leader", "healthy")
    follower = mock_arm("follower", "follower", "healthy")
    leader.joints["wrist_roll"] = JointCalibration("wrist_roll", 5, 0, 0, 0, 4095)
    follower.joints["wrist_roll"] = JointCalibration("wrist_roll", 5, 0, 1800, 0, 4095)
    result = check_calibration(leader, follower)
    wrist = [item for item in result.findings if "differ by 1800" in item.message]
    assert wrist and wrist[0].status is Status.WARN
    assert "heuristic" in wrist[0].message


def test_resolve_legacy_directory(tmp_path: Path) -> None:
    legacy = tmp_path / "robots" / "so101_follower"
    legacy.mkdir(parents=True)
    payload = {
        name: {
            "id": motor_id,
            "drive_mode": 0,
            "homing_offset": 0,
            "range_min": 0 if name == "wrist_roll" else 100,
            "range_max": 4095 if name == "wrist_roll" else 3000,
        }
        for name, motor_id in SO_ARM_MOTORS.items()
    }
    (legacy / "follower.json").write_text(json.dumps(payload), encoding="utf-8")
    arm = resolve_arm(tmp_path, "follower", "follower")
    assert arm.path_kind == "legacy"
    result = check_calibration(mock_arm("leader", "leader", "healthy"), arm)
    assert result.status is Status.FAIL
    assert any("legacy" in item.message for item in result.findings)


def test_camera_bandwidth_and_fps() -> None:
    assert check_cameras(mock_cameras("healthy"), fps_measured=True).status is Status.PASS
    crowded = check_cameras(mock_cameras("issues"), fps_measured=True, simulated=True)
    assert crowded.status is Status.FAIL
    assert crowded.simulated is True
    yuyv = CameraInfo("front", "/dev/video0", 640, 480, 30, 30, "YUYV", "usb2", "hub")
    assert estimate_bytes_per_second(yuyv) == 640 * 480 * 2 * 30


def test_dataset_timestamps_and_v21(tmp_path: Path) -> None:
    gaps = analyze_timestamps([EpisodeFrames(0, [0.0, 0.0, 1.0])], fps=30)
    assert any(item.status is Status.FAIL and "duplicate" in item.message for item in gaps)
    assert any(item.status is Status.FAIL and "gap" in item.message for item in gaps)

    assert check_dataset(mock_dataset("healthy")).status is Status.PASS
    legacy = check_dataset(mock_dataset("issues"))
    assert legacy.status is Status.FAIL
    assert "v2.1" in legacy.summary or any("v2.1" in item.message for item in legacy.findings)

    root = tmp_path / "dataset"
    (root / "meta").mkdir(parents=True)
    info = {
        "codebase_version": "v3.0",
        "fps": 30,
        "total_frames": 0,
        "total_episodes": 0,
        "features": {"observation.images.front": {"dtype": "video", "shape": [480, 640, 3]}},
    }
    (root / "meta" / "info.json").write_text(json.dumps(info), encoding="utf-8")
    loaded = check_dataset(load_dataset(root))
    assert loaded.status is Status.FAIL
    assert any("Missing video" in item.message for item in loaded.findings)


def test_training_thresholds() -> None:
    assert check_training(mock_training("healthy")).status is Status.PASS
    tight = check_training(mock_training("issues"))
    assert tight.status is Status.FAIL
    assert "MiB" in tight.summary or "GiB" in tight.summary


def test_skipped_dataset_and_unopened_bus() -> None:
    skipped = check_dataset(None)
    assert skipped.status is Status.WARN
    from so101_doctor.models import ServoScan

    closed = check_servo_bus(
        ServoScan("", 1_000_000, [], [1, 2, 3, 4, 5, 6], 0, 0, 0, False, ["not opened"])
    )
    assert closed.status is Status.WARN
    assert closed.needs_real_hardware_validation is True
