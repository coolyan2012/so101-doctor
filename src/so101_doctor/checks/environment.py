# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Python, LeRobot, and the libraries a record/train loop imports."""

from __future__ import annotations

from so101_doctor.constants import LEROBOT_MIN_PYTHON, LEROBOT_STUDIED_VERSION
from so101_doctor.models import (
    EnvironmentSnapshot,
    Finding,
    Status,
    result_from_findings,
    snapshot_evidence,
    CheckResult,
)
from so101_doctor.versions import parse_version, version_at_least


def check_environment(
    snapshot: EnvironmentSnapshot,
    *,
    simulated: bool = False,
) -> CheckResult:
    findings: list[Finding] = []
    python_version = parse_version(snapshot.python)
    if python_version is None:
        findings.append(
            Finding(
                Status.FAIL,
                f"Python version {snapshot.python!r} could not be parsed.",
                "Install CPython 3.12 or newer. LeRobot 0.7 requires Python >= 3.12.",
            )
        )
    elif python_version < (3, 10):
        findings.append(
            Finding(
                Status.FAIL,
                f"Python {snapshot.python} is older than 3.10.",
                "Install CPython 3.12 or newer before installing LeRobot 0.7.",
            )
        )
    elif python_version < LEROBOT_MIN_PYTHON:
        findings.append(
            Finding(
                Status.WARN,
                f"Python {snapshot.python} can run this doctor, and LeRobot {LEROBOT_STUDIED_VERSION} requires Python >= 3.12.",
                "Create the LeRobot environment with Python 3.12. Keep using this doctor on 3.10+ to read the report.",
            )
        )
    else:
        findings.append(Finding(Status.PASS, f"Python {snapshot.python} meets the LeRobot 0.7 requirement (>= 3.12)."))

    findings.append(_lerobot_finding(snapshot.lerobot))
    findings.extend(_torch_findings(snapshot))
    findings.append(_optional_tool("ffmpeg", snapshot.ffmpeg, _FFMPEG_HINT))
    findings.append(_optional_tool("opencv", snapshot.opencv, _OPENCV_HINT))

    passed = [item for item in findings if item.status is Status.PASS]
    summary = (
        f"Python {snapshot.python}, LeRobot {snapshot.lerobot or 'not installed'}, "
        f"torch {snapshot.torch or 'not installed'}, ffmpeg {snapshot.ffmpeg or 'not installed'}, "
        f"opencv {snapshot.opencv or 'not installed'}."
    )
    if not passed and findings:
        summary = findings[0].message
    return result_from_findings(
        check_id="environment",
        title="Python, LeRobot, and key dependencies",
        findings=findings,
        evidence=snapshot_evidence(snapshot),
        needs_real_hardware_validation=False,
        simulated=simulated,
        pass_summary=summary,
    )


def _lerobot_finding(version: str | None) -> Finding:
    if version is None:
        return Finding(
            Status.WARN,
            "LeRobot is not installed in this interpreter.",
            "Install LeRobot in the environment you record and train with. "
            f"This doctor was written against LeRobot {LEROBOT_STUDIED_VERSION} and does not vendor it. "
            "`lerobot-info` prints the same stack once it is installed.",
        )
    parsed = parse_version(version)
    if parsed is None:
        return Finding(
            Status.WARN,
            f"LeRobot version {version!r} could not be parsed.",
            "Reinstall lerobot from a release tag and rerun `lerobot-info`.",
        )
    if parsed < (0, 4):
        return Finding(
            Status.FAIL,
            f"LeRobot {version} still uses the lerobot.common package layout.",
            "Upgrade to LeRobot 0.7.x. Calibration files, motor classes, and dataset v3.0 all moved after 0.3.",
        )
    if parsed[:2] == (0, 5):
        return Finding(
            Status.WARN,
            f"LeRobot {version} is the 0.5 line from wrist-roll calibration issue #3193.",
            "Upgrade to LeRobot 0.7.x. Current main clamps a homing offset that 0.5.1 rejected with "
            "'Magnitude exceeds 2047'. The leader and follower still need the same wrist pose at the start of calibration.",
        )
    if parsed < (0, 7):
        return Finding(
            Status.WARN,
            f"LeRobot {version} is older than {LEROBOT_STUDIED_VERSION}, which this doctor describes.",
            "Upgrade to 0.7.x so calibration lands in robots/so_follower and teleoperators/so_leader. "
            "FeetechMotorsBus is a deprecated alias of SerialMotorsBus on current main.",
        )
    return Finding(
        Status.PASS,
        f"LeRobot {version} is in the 0.7 line this doctor was written against ({LEROBOT_STUDIED_VERSION}).",
    )


def _torch_findings(snapshot: EnvironmentSnapshot) -> list[Finding]:
    findings: list[Finding] = []
    if snapshot.torch is None:
        findings.append(
            Finding(
                Status.WARN,
                "PyTorch is not installed.",
                "Install a CUDA torch build before training. `lerobot-info` reports the torch and CUDA versions.",
            )
        )
        return findings
    if not version_at_least(snapshot.torch, (2, 7)):
        findings.append(
            Finding(
                Status.WARN,
                f"PyTorch {snapshot.torch} is older than the 2.7 floor in LeRobot {LEROBOT_STUDIED_VERSION}.",
                "Install torch>=2.7,<2.16 to match current LeRobot.",
            )
        )
    else:
        findings.append(Finding(Status.PASS, f"PyTorch {snapshot.torch} is installed."))
    if snapshot.cuda_available is False:
        findings.append(
            Finding(
                Status.WARN,
                "This PyTorch build does not see a CUDA device.",
                "CPU training runs, and it is slow for image policies. Install a CUDA wheel and a driver, then confirm with `lerobot-info`.",
            )
        )
    elif snapshot.cuda_available:
        cuda = snapshot.cuda_version or "unknown"
        findings.append(Finding(Status.PASS, f"CUDA is available (runtime {cuda})."))
    return findings


_FFMPEG_HINT = (
    "Install ffmpeg on PATH. LeRobot records and decodes dataset videos with ffmpeg / torchcodec, "
    "and `lerobot-info` already prints the ffmpeg version."
)
_OPENCV_HINT = (
    "Install opencv-python-headless (LeRobot pins >=4.10,<4.15). "
    "Camera discovery stays in `lerobot-find-cameras`; this doctor only reports whether import works."
)


def _optional_tool(name: str, version: str | None, hint: str) -> Finding:
    if version is None:
        return Finding(Status.WARN, f"{name} was not found.", hint)
    return Finding(Status.PASS, f"{name} {version} is available.")
