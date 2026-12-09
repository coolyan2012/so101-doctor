# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Static checks for LeRobot 0.7 SO-arm calibration JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from so101_doctor.constants import (
    CANONICAL_FOLLOWER_DIR,
    CANONICAL_LEADER_DIR,
    HOMING_MISMATCH_WARN_TICKS,
    HOMING_OFFSET_MAX_MAGNITUDE,
    LEGACY_FOLLOWER_DIRS,
    LEGACY_LEADER_DIRS,
    SO_ARM_MOTORS,
    STS3215_POSITION_MAX,
    WRIST_ROLL,
)
from so101_doctor.models import (
    ArmCalibration,
    CheckResult,
    Finding,
    JointCalibration,
    Status,
    result_from_findings,
)

_JOINT_FIELDS = ("id", "drive_mode", "homing_offset", "range_min", "range_max")


def canonical_relative(role: str, robot_id: str) -> str:
    folder = CANONICAL_FOLLOWER_DIR if role == "follower" else CANONICAL_LEADER_DIR
    return f"{folder}/{robot_id}.json"


def load_arm_file(
    path: Path | None,
    *,
    role: str,
    robot_id: str,
    path_kind: str,
    canonical_path: str,
) -> ArmCalibration:
    if path is None or not path.is_file():
        return ArmCalibration(
            role=role,
            robot_id=robot_id,
            path=str(path) if path else None,
            canonical_path=canonical_path,
            path_kind="missing" if path_kind == "canonical" else path_kind,
            joints={},
            parse_error=None if path is None else f"No calibration file at {path}",
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return ArmCalibration(
            role=role,
            robot_id=robot_id,
            path=str(path),
            canonical_path=canonical_path,
            path_kind=path_kind,
            joints={},
            parse_error=f"Calibration file is not JSON ({exc}).",
        )
    if not isinstance(payload, dict):
        return ArmCalibration(
            role=role,
            robot_id=robot_id,
            path=str(path),
            canonical_path=canonical_path,
            path_kind=path_kind,
            joints={},
            parse_error="Calibration JSON must be an object keyed by joint name.",
        )
    joints: dict[str, JointCalibration] = {}
    for name, raw in payload.items():
        joints[str(name)] = _parse_joint(str(name), raw)
    stem_kind = path_kind
    if path.stem != robot_id and path_kind == "canonical":
        stem_kind = "wrong_id"
    return ArmCalibration(
        role=role,
        robot_id=robot_id,
        path=str(path),
        canonical_path=canonical_path,
        path_kind=stem_kind,
        joints=joints,
    )


def resolve_arm(root: Path, role: str, robot_id: str) -> ArmCalibration:
    """Find the 0.7 file, and report a legacy folder when that is the only copy."""
    relative = canonical_relative(role, robot_id)
    canonical = root / relative
    legacy_dirs = LEGACY_FOLLOWER_DIRS if role == "follower" else LEGACY_LEADER_DIRS
    if canonical.is_file():
        return load_arm_file(
            canonical,
            role=role,
            robot_id=robot_id,
            path_kind="canonical",
            canonical_path=str(canonical),
        )
    for legacy in legacy_dirs:
        candidate = root / legacy / f"{robot_id}.json"
        if candidate.is_file():
            return load_arm_file(
                candidate,
                role=role,
                robot_id=robot_id,
                path_kind="legacy",
                canonical_path=str(canonical),
            )
    folder = canonical.parent
    if folder.is_dir():
        others = sorted(path.name for path in folder.glob("*.json"))
        if others:
            arm = load_arm_file(
                folder / others[0],
                role=role,
                robot_id=robot_id,
                path_kind="wrong_id",
                canonical_path=str(canonical),
            )
            arm.parse_error = (
                f"Expected {robot_id}.json and found {', '.join(others)} in {folder}."
            )
            return arm
    return load_arm_file(
        canonical,
        role=role,
        robot_id=robot_id,
        path_kind="missing",
        canonical_path=str(canonical),
    )


def check_calibration(
    leader: ArmCalibration,
    follower: ArmCalibration,
    *,
    simulated: bool = False,
) -> CheckResult:
    findings: list[Finding] = []
    findings.extend(_arm_findings(leader))
    findings.extend(_arm_findings(follower))
    findings.extend(_pair_findings(leader, follower))
    evidence = {
        "leader": _arm_evidence(leader),
        "follower": _arm_evidence(follower),
        "note": (
            "Homing-offset numbers are compared only as a file heuristic. "
            "They equal (raw position at the calibration pose - 2047) on Feetech, "
            "so two arms match physically when both were posed the same way, "
            "not when the stored integers happen to be equal. "
            "Confirming that pose needs the arms."
        ),
    }
    return result_from_findings(
        check_id="calibration",
        title="Calibration files",
        findings=findings,
        evidence=evidence,
        needs_real_hardware_validation=True,
        simulated=simulated,
        pass_summary=(
            f"Leader {leader.robot_id} and follower {follower.robot_id} calibration files "
            "match the LeRobot 0.7 joint map. Physical wrist zeros were not measured."
        ),
    )


def _arm_findings(arm: ArmCalibration) -> list[Finding]:
    findings: list[Finding] = []
    role = arm.role
    if arm.path_kind == "missing" or (arm.parse_error and not arm.joints):
        looked = arm.canonical_path
        findings.append(
            Finding(
                Status.FAIL,
                arm.parse_error or f"Missing {role} calibration for id {arm.robot_id!r}. Looked for {looked}.",
                f"Run `lerobot-calibrate` for the {role}. LeRobot 0.7 stores it at {arm.canonical_path}. "
                "The CLI type is still so101_follower / so101_leader; the directory name is so_follower / so_leader.",
            )
        )
        return findings
    if arm.path_kind == "legacy":
        findings.append(
            Finding(
                Status.FAIL,
                f"{role} calibration is in a legacy folder ({arm.path}), not {arm.canonical_path}.",
                f"Move the file to {arm.canonical_path}. LeRobot 0.7 loads robots/so_follower and "
                "teleoperators/so_leader. Older tutorials used so101_follower and so101_leader as directory names. "
                "Copy the file; this doctor does not modify it.",
            )
        )
    elif arm.path_kind == "wrong_id":
        findings.append(
            Finding(
                Status.FAIL,
                arm.parse_error
                or f"{role} file {arm.path} does not match robot id {arm.robot_id!r}.",
                f"Rename it to {arm.robot_id}.json or pass that id to lerobot-calibrate. "
                "The filename is the robot id LeRobot loads.",
            )
        )
    elif arm.path_kind == "canonical":
        findings.append(
            Finding(Status.PASS, f"{role} calibration path matches {arm.canonical_path}.")
        )
    else:
        findings.append(Finding(Status.PASS, f"{role} calibration loaded from {arm.path}."))

    if arm.parse_error and arm.joints:
        findings.append(Finding(Status.FAIL, arm.parse_error, "Fix the filename so it matches --leader-id / --follower-id."))

    missing = [name for name in SO_ARM_MOTORS if name not in arm.joints]
    if missing:
        findings.append(
            Finding(
                Status.FAIL,
                f"{role} calibration is missing joints: {', '.join(missing)}.",
                "Recalibrate with `lerobot-calibrate`. The SO-101 map is six STS3215 joints.",
            )
        )
    for name, joint in arm.joints.items():
        findings.extend(_joint_findings(role, name, joint))
    return findings


def _joint_findings(role: str, name: str, joint: JointCalibration) -> list[Finding]:
    findings: list[Finding] = []
    label = f"{role} {name}"
    if joint.parse_error:
        findings.append(
            Finding(
                Status.FAIL,
                f"{label}: {joint.parse_error}",
                "Rewrite the joint as a JSON object with id, drive_mode, homing_offset, range_min, and range_max. "
                "That is the MotorCalibration record LeRobot 0.7 dumps.",
            )
        )
        return findings
    expected_id = SO_ARM_MOTORS.get(name)
    if expected_id is None:
        findings.append(
            Finding(
                Status.WARN,
                f"{label} is not part of the SO-101 joint map.",
                "Remove unknown joints or confirm this file belongs to another robot.",
            )
        )
    elif joint.motor_id != expected_id:
        findings.append(
            Finding(
                Status.FAIL,
                f"{label} has motor id {joint.motor_id}; the SO-101 map uses {expected_id}.",
                "LeRobot's is_calibrated() compares ranges and homing offsets by joint name and ignores ids. "
                "Fix the id in the file and on the servo with `lerobot-setup-motors` so they agree.",
            )
        )
    offset = joint.homing_offset
    if offset is None:
        findings.append(Finding(Status.FAIL, f"{label} has no homing_offset.", "Recalibrate this arm."))
    else:
        magnitude = abs(offset)
        if magnitude > HOMING_OFFSET_MAX_MAGNITUDE:
            findings.append(
                Finding(
                    Status.FAIL,
                    f"{label} homing_offset {offset} is outside the STS3215 sign-magnitude range "
                    f"[-{HOMING_OFFSET_MAX_MAGNITUDE}, {HOMING_OFFSET_MAX_MAGNITUDE}].",
                    "LeRobot 0.5.1 raised 'Magnitude exceeds 2047' here. Current main clamps the write to ±2047, "
                    "which leaves the joint one tick off the half turn. Recalibrate with the joint near raw position 2048. "
                    "For wrist_roll, pose the gripper before pressing ENTER.",
                )
            )
        elif magnitude == HOMING_OFFSET_MAX_MAGNITUDE:
            findings.append(
                Finding(
                    Status.WARN,
                    f"{label} homing_offset is at the ±{HOMING_OFFSET_MAX_MAGNITUDE} clamp rail.",
                    "The calibration pose was far from encoder center. Pose the joint near raw 2048 and recalibrate.",
                )
            )
    range_min = joint.range_min
    range_max = joint.range_max
    if range_min is None or range_max is None:
        findings.append(Finding(Status.FAIL, f"{label} is missing range_min or range_max.", "Recalibrate this arm."))
        return findings
    if range_min < 0 or range_max > STS3215_POSITION_MAX or range_min >= range_max:
        findings.append(
            Finding(
                Status.FAIL,
                f"{label} range [{range_min}, {range_max}] is outside 0..{STS3215_POSITION_MAX} or empty.",
                "Recalibrate. A 12-bit STS3215 reports positions 0 through 4095.",
            )
        )
        return findings
    span = range_max - range_min
    if name == WRIST_ROLL:
        if range_min != 0 or range_max != STS3215_POSITION_MAX:
            findings.append(
                Finding(
                    Status.WARN,
                    f"{label} range is [{range_min}, {range_max}]. LeRobot 0.7 records wrist_roll as a full turn, 0..4095.",
                    "Current so_follower and so_leader pass full_turn_motors=['wrist_roll'], so the stored range is the whole encoder. "
                    "A partial range means this file came from an older procedure, or wrist_roll was removed from that list. "
                    "Use the same procedure on the leader and the follower. Issue #3193's zero mismatch gets worse when the two files disagree.",
                )
            )
        else:
            findings.append(
                Finding(
                    Status.PASS,
                    f"{label} is a full-turn joint (0..4095), matching LeRobot 0.7.",
                )
            )
    elif span < 100:
        findings.append(
            Finding(
                Status.WARN,
                f"{label} recorded range is only {span} ticks.",
                "Move that joint through its whole travel during `lerobot-calibrate`. "
                "A joint that was not moved is stored with equal min and max and calibration aborts; a tiny span still normalizes badly.",
            )
        )
    return findings


def _pair_findings(leader: ArmCalibration, follower: ArmCalibration) -> list[Finding]:
    findings: list[Finding] = []
    leader_wrist = leader.joints.get(WRIST_ROLL)
    follower_wrist = follower.joints.get(WRIST_ROLL)
    if leader_wrist and follower_wrist and not leader_wrist.parse_error and not follower_wrist.parse_error:
        leader_full = _is_full_turn(leader_wrist)
        follower_full = _is_full_turn(follower_wrist)
        if leader_full != follower_full:
            findings.append(
                Finding(
                    Status.FAIL,
                    "wrist_roll range convention differs between leader and follower "
                    f"(leader full-turn={leader_full}, follower full-turn={follower_full}).",
                    "Recalibrate both arms with the same LeRobot version. "
                    "Issue #3193: treating wrist_roll as a full turn on one arm and as a limited joint on the other "
                    "makes the teleop zeros diverge. Pose both grippers the same way before pressing ENTER.",
                )
            )
        if (
            leader_wrist.homing_offset is not None
            and follower_wrist.homing_offset is not None
            and abs(leader_wrist.homing_offset) <= HOMING_OFFSET_MAX_MAGNITUDE
            and abs(follower_wrist.homing_offset) <= HOMING_OFFSET_MAX_MAGNITUDE
        ):
            gap = abs(leader_wrist.homing_offset - follower_wrist.homing_offset)
            if gap > HOMING_MISMATCH_WARN_TICKS:
                findings.append(
                    Finding(
                        Status.WARN,
                        f"wrist_roll homing offsets differ by {gap} ticks "
                        f"(leader {leader_wrist.homing_offset}, follower {follower_wrist.homing_offset}). "
                        "This is a file heuristic, not a measured physical error.",
                        "Hold both grippers in the same pose (jaws aligned the way you teleoperate) and recalibrate. "
                        "LeRobot sets the wrist zero from that starting position. "
                        "A Seeed user whose encoder middle was not 2048 also recentered the servo with the RoboController tool "
                        "before calibrating. Comparing the integers cannot prove the horns match; the arms have to be posed together.",
                    )
                )
            else:
                findings.append(
                    Finding(
                        Status.PASS,
                        f"wrist_roll homing offsets are within {HOMING_MISMATCH_WARN_TICKS} ticks. "
                        "That only says the stored numbers are close.",
                    )
                )
        if (
            leader_wrist.drive_mode is not None
            and follower_wrist.drive_mode is not None
            and leader_wrist.drive_mode != follower_wrist.drive_mode
        ):
            findings.append(
                Finding(
                    Status.WARN,
                    f"wrist_roll drive_mode differs (leader {leader_wrist.drive_mode}, follower {follower_wrist.drive_mode}). "
                    "On Feetech, drive_mode is applied in software and is not written to the servo.",
                    "Recalibrate both arms without mixing inverted and non-inverted wrist settings.",
                )
            )
    return findings


def _is_full_turn(joint: JointCalibration) -> bool:
    return joint.range_min == 0 and joint.range_max == STS3215_POSITION_MAX


def _parse_joint(name: str, raw: object) -> JointCalibration:
    if isinstance(raw, list):
        return JointCalibration(
            name=name,
            motor_id=None,
            drive_mode=None,
            homing_offset=None,
            range_min=None,
            range_max=None,
            parse_error="legacy positional calibration entry; expected an object with "
            + ", ".join(_JOINT_FIELDS),
        )
    if not isinstance(raw, dict):
        return JointCalibration(
            name=name,
            motor_id=None,
            drive_mode=None,
            homing_offset=None,
            range_min=None,
            range_max=None,
            parse_error=f"joint entry has type {type(raw).__name__}",
        )
    values: dict[str, int | None] = {}
    for field in _JOINT_FIELDS:
        if field not in raw:
            values[field] = None
            continue
        try:
            values[field] = int(raw[field])
        except (TypeError, ValueError):
            return JointCalibration(
                name=name,
                motor_id=None,
                drive_mode=None,
                homing_offset=None,
                range_min=None,
                range_max=None,
                parse_error=f"{field} is not an integer",
            )
    return JointCalibration(
        name=name,
        motor_id=values["id"],
        drive_mode=values["drive_mode"],
        homing_offset=values["homing_offset"],
        range_min=values["range_min"],
        range_max=values["range_max"],
    )


def _arm_evidence(arm: ArmCalibration) -> dict[str, object]:
    return {
        "role": arm.role,
        "robot_id": arm.robot_id,
        "path": arm.path,
        "canonical_path": arm.canonical_path,
        "path_kind": arm.path_kind,
        "parse_error": arm.parse_error,
        "joints": {
            name: {
                "motor_id": joint.motor_id,
                "drive_mode": joint.drive_mode,
                "homing_offset": joint.homing_offset,
                "range_min": joint.range_min,
                "range_max": joint.range_max,
                "parse_error": joint.parse_error,
            }
            for name, joint in arm.joints.items()
        },
    }
