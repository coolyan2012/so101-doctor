# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Facts about the SO-101 / LeRobot 0.7 setup this doctor understands.

Register addresses and the homing-offset magnitude come from the public
Feetech STS3215 memory map and from LeRobot's documented calibration
behavior. The on-wire probe that uses them has not been run on an arm.
"""

from __future__ import annotations

TOOL_NAME = "so101-doctor"

# LeRobot main on 2026-12-09 (pyproject version).
LEROBOT_STUDIED_VERSION = "0.7.1"
LEROBOT_MIN_PYTHON = (3, 12)
# SerialMotorsBus.default_baudrate
EXPECTED_BAUD_RATE = 1_000_000
# 12-bit encoder. Half turn used by set_half_turn_homings is (4096 - 1) // 2.
STS3215_RESOLUTION = 4096
STS3215_POSITION_MAX = STS3215_RESOLUTION - 1
STS3215_HALF_TURN = (STS3215_RESOLUTION - 1) // 2
# Sign-magnitude homing offset, sign bit 11. Magnitude above this cannot be written.
HOMING_OFFSET_MAX_MAGNITUDE = 2047
# Feetech present = actual + sign * offset, and the Feetech sign subtracts.
FEETECH_HOMING_SIGN = -1

# Present_Position on the STS/SMS control table. Needs real-hardware validation.
STS_PRESENT_POSITION_ADDR = 56
STS_PRESENT_POSITION_LEN = 2

STS_PING = 0x01
STS_SYNC_READ = 0x82
STS_BROADCAST_ID = 0xFE

SO_ARM_MOTORS: dict[str, int] = {
    "shoulder_pan": 1,
    "shoulder_lift": 2,
    "elbow_flex": 3,
    "wrist_flex": 4,
    "wrist_roll": 5,
    "gripper": 6,
}
EXPECTED_SERVO_IDS: tuple[int, ...] = tuple(SO_ARM_MOTORS.values())
WRIST_ROLL = "wrist_roll"

# Class.name folders in LeRobot 0.7. CLI type names are still so101_follower / so101_leader.
CANONICAL_FOLLOWER_DIR = "robots/so_follower"
CANONICAL_LEADER_DIR = "teleoperators/so_leader"
LEGACY_FOLLOWER_DIRS: tuple[str, ...] = (
    "robots/so101_follower",
    "robots/so100_follower",
    "so101_follower",
    "so100_follower",
)
LEGACY_LEADER_DIRS: tuple[str, ...] = (
    "teleoperators/so101_leader",
    "teleoperators/so100_leader",
    "so101_leader",
    "so100_leader",
)

# Current dataset codebase_version written by LeRobotDatasetMetadata.
DATASET_CODEBASE_VERSION = "v3.0"

# Image-policy training on two 640x480 cameras is uncomfortable below 8 GiB.
VRAM_WARN_MIB = 8192
VRAM_FAIL_MIB = 4096
DISK_WARN_BYTES = 20 * 1024**3
DISK_FAIL_BYTES = 5 * 1024**3

# Practical USB payload budgets used only for the bandwidth hint.
USB2_BUDGET_BYTES_PER_S = 30_000_000
USB3_BUDGET_BYTES_PER_S = 300_000_000

# Offset gap above which leader and follower files deserve a second look.
# This is a file heuristic, not a measurement of the physical zero.
HOMING_MISMATCH_WARN_TICKS = 256

DISCLAIMER = (
    "SO-101 Doctor 0.1.0 has not been validated on a physical SO-100 or SO-101 arm. "
    "PlayYan Robotics Lab does not have an arm on this bench. "
    "Any servo, camera, or port result is either a simulation or an unvalidated local probe. "
    "Hardware-dependent checks are marked needs real-hardware validation."
)

SIMULATED_BANNER = (
    "SIMULATED / MOCK. These results were produced from fixtures, not from a connected arm, "
    "camera, or serial bus. Do not treat them as a hardware diagnosis."
)
