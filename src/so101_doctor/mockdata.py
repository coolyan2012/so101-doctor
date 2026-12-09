# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""In-memory fixtures. Every --mock result is labeled simulated."""

from __future__ import annotations

from so101_doctor.checks.calibration import canonical_relative
from so101_doctor.constants import EXPECTED_BAUD_RATE, EXPECTED_SERVO_IDS, SO_ARM_MOTORS, STS3215_POSITION_MAX
from so101_doctor.models import (
    ArmCalibration,
    CameraInfo,
    DatasetView,
    EnvironmentSnapshot,
    EpisodeFrames,
    JointCalibration,
    SerialPortInfo,
    ServoScan,
    TrainingSnapshot,
)


def mock_environment(scenario: str) -> EnvironmentSnapshot:
    if scenario == "issues":
        return EnvironmentSnapshot(
            python="3.10.18",
            lerobot="0.5.1",
            torch="2.2.0",
            cuda_available=False,
            cuda_version=None,
            ffmpeg=None,
            opencv=None,
        )
    return EnvironmentSnapshot(
        python="3.12.3",
        lerobot="0.7.1",
        torch="2.7.1+cu128",
        cuda_available=True,
        cuda_version="12.8",
        ffmpeg="6.1.1",
        opencv="4.10.0",
    )


def mock_ports(scenario: str) -> list[SerialPortInfo]:
    if scenario == "issues":
        return [
            SerialPortInfo(
                device="/dev/ttyACM0",
                description="Feetech USB (simulated)",
                hwid="USB VID:PID=1A86:7523",
                by_id=None,
                accessible=False,
                dialout_member=False,
            )
        ]
    return [
        SerialPortInfo(
            device="/dev/ttyACM0",
            description="leader board (simulated)",
            hwid="USB VID:PID=1A86:7523",
            by_id="/dev/serial/by-id/usb-feetech-leader-sim",
            accessible=True,
            dialout_member=True,
        ),
        SerialPortInfo(
            device="/dev/ttyACM1",
            description="follower board (simulated)",
            hwid="USB VID:PID=1A86:7523",
            by_id="/dev/serial/by-id/usb-feetech-follower-sim",
            accessible=True,
            dialout_member=True,
        ),
    ]


def mock_servo(scenario: str) -> ServoScan:
    if scenario == "issues":
        return ServoScan(
            port="/dev/ttyACM0",
            baud_rate=115_200,
            ids_present=[1, 2, 3, 3, 5],
            expected_ids=list(EXPECTED_SERVO_IDS),
            sync_reads=20,
            sync_read_failures=8,
            read_errors=8,
            opened=True,
            notes=["Simulated sync-read failures. No arm was contacted."],
        )
    return ServoScan(
        port="/dev/ttyACM1",
        baud_rate=EXPECTED_BAUD_RATE,
        ids_present=list(EXPECTED_SERVO_IDS),
        expected_ids=list(EXPECTED_SERVO_IDS),
        sync_reads=20,
        sync_read_failures=0,
        read_errors=0,
        opened=True,
        notes=["Simulated clean bus. No arm was contacted."],
    )


def mock_arm(role: str, robot_id: str, scenario: str) -> ArmCalibration:
    canonical = canonical_relative(role, robot_id)
    if scenario == "issues" and role == "follower":
        joints = _joints(homing={name: 20 for name in SO_ARM_MOTORS})
        joints["wrist_roll"] = JointCalibration(
            name="wrist_roll",
            motor_id=5,
            drive_mode=0,
            homing_offset=3000,
            range_min=1000,
            range_max=3000,
        )
        joints["gripper"] = JointCalibration(
            name="gripper",
            motor_id=9,
            drive_mode=0,
            homing_offset=0,
            range_min=2000,
            range_max=2000,
        )
        return ArmCalibration(
            role=role,
            robot_id=robot_id,
            path=f"/simulated/legacy/so101_follower/{robot_id}.json",
            canonical_path=f"/simulated/{canonical}",
            path_kind="legacy",
            joints=joints,
        )
    if scenario == "issues" and role == "leader":
        joints = _joints(homing={name: 0 for name in SO_ARM_MOTORS})
        joints["wrist_roll"] = JointCalibration(
            name="wrist_roll",
            motor_id=5,
            drive_mode=1,
            homing_offset=100,
            range_min=0,
            range_max=STS3215_POSITION_MAX,
        )
        return ArmCalibration(
            role=role,
            robot_id=robot_id,
            path=f"/simulated/robots/so_follower/other_arm.json",
            canonical_path=f"/simulated/{canonical}",
            path_kind="wrong_id",
            joints=joints,
            parse_error=f"Expected {robot_id}.json and found other_arm.json.",
        )
    offsets = {"leader": 12, "follower": 40}
    return ArmCalibration(
        role=role,
        robot_id=robot_id,
        path=f"/simulated/{canonical}",
        canonical_path=f"/simulated/{canonical}",
        path_kind="canonical",
        joints=_joints(homing={name: offsets.get(role, 0) for name in SO_ARM_MOTORS}),
    )


def mock_cameras(scenario: str) -> list[CameraInfo]:
    if scenario == "issues":
        return [
            CameraInfo("front", "/dev/video0", 1280, 720, 30, 8, "YUYV", "usb2", "1-2"),
            CameraInfo("wrist", "/dev/video2", 1280, 720, 30, 8, "YUYV", "usb2", "1-2"),
            CameraInfo("side", "/dev/video4", 640, 480, 30, 10, "YUYV", "usb2", "1-2"),
        ]
    return [
        CameraInfo("front", "/dev/video0", 640, 480, 30, 30, "MJPG", "usb3", "2-1"),
        CameraInfo("wrist", "/dev/video2", 640, 480, 30, 30, "MJPG", "usb3", "2-3"),
    ]


def mock_dataset(scenario: str) -> DatasetView:
    if scenario == "issues":
        return DatasetView(
            root="/simulated/dataset",
            codebase_version="v2.1",
            fps=30,
            total_frames=100,
            total_episodes=2,
            video_keys=["observation.images.front"],
            missing_videos=["videos/chunk-000/observation.images.front/episode_000000.mp4"],
            present_videos=[],
            video_fps={"observation.images.front": 15.0},
            episodes=[
                EpisodeFrames(0, [0.0, 0.0, 0.5]),
                EpisodeFrames(1, [0.0, 1 / 30]),
            ],
            row_count=5,
        )
    step = 1 / 30
    episodes = [
        EpisodeFrames(0, [index * step for index in range(10)]),
        EpisodeFrames(1, [index * step for index in range(10)]),
    ]
    return DatasetView(
        root="/simulated/dataset",
        codebase_version="v3.0",
        fps=30,
        total_frames=20,
        total_episodes=2,
        video_keys=["observation.images.front"],
        missing_videos=[],
        present_videos=["videos/observation.images.front/chunk-000/file-000.mp4"],
        video_fps={"observation.images.front": 30.0},
        episodes=episodes,
        row_count=20,
    )


def mock_training(scenario: str) -> TrainingSnapshot:
    if scenario == "issues":
        return TrainingSnapshot(
            gpu_name="Simulated 4GB GPU",
            vram_mib=4096 - 512,
            disk_free_bytes=3 * 1024**3,
            disk_path="/simulated",
            cuda_available=True,
        )
    return TrainingSnapshot(
        gpu_name="Simulated 24GB GPU",
        vram_mib=24576,
        disk_free_bytes=100 * 1024**3,
        disk_path="/simulated",
        cuda_available=True,
    )


def _joints(homing: dict[str, int]) -> dict[str, JointCalibration]:
    joints: dict[str, JointCalibration] = {}
    for name, motor_id in SO_ARM_MOTORS.items():
        if name == "wrist_roll":
            range_min, range_max = 0, STS3215_POSITION_MAX
        elif name == "gripper":
            range_min, range_max = 1800, 3400
        else:
            range_min, range_max = 800, 3200
        joints[name] = JointCalibration(
            name=name,
            motor_id=motor_id,
            drive_mode=0,
            homing_offset=homing[name],
            range_min=range_min,
            range_max=range_max,
        )
    return joints
