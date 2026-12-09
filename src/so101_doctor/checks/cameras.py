# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Camera enumeration, fps, and a USB-bandwidth hint."""

from __future__ import annotations

from collections import defaultdict

from so101_doctor.constants import USB2_BUDGET_BYTES_PER_S, USB3_BUDGET_BYTES_PER_S
from so101_doctor.models import CameraInfo, CheckResult, Finding, Status, result_from_findings

_COMPRESSED = {"MJPG", "MJPEG", "H264", "H265", "HEVC"}


def estimate_bytes_per_second(camera: CameraInfo) -> float:
    fps = camera.actual_fps if camera.actual_fps is not None else camera.requested_fps
    if not fps or camera.width <= 0 or camera.height <= 0:
        return 0.0
    if camera.pixel_format.upper() in _COMPRESSED:
        # Rough compressed size. Real MJPG varies with the scene.
        return camera.width * camera.height * fps * 0.15
    # YUYV / unknown: 16 bits per pixel.
    return camera.width * camera.height * 2 * fps


def budget_for(speed: str) -> tuple[int, str]:
    normalized = speed.lower().replace("-", "")
    if "usb3" in normalized or normalized in {"5000", "10000", "super", "superspeed"}:
        return USB3_BUDGET_BYTES_PER_S, "USB 3"
    return USB2_BUDGET_BYTES_PER_S, "USB 2"


def check_cameras(
    cameras: list[CameraInfo],
    *,
    simulated: bool = False,
    fps_measured: bool = True,
) -> CheckResult:
    findings: list[Finding] = []
    if not cameras:
        findings.append(
            Finding(
                Status.WARN,
                "No cameras were enumerated.",
                "Plug in the cameras and rerun with --probe-cameras, or use `lerobot-find-cameras opencv`. "
                "A training-only machine can ignore this warning.",
            )
        )
    else:
        if not fps_measured:
            findings.append(
                Finding(
                    Status.WARN,
                    "Cameras were listed and frames-per-second were not measured.",
                    "Rerun with --probe-cameras to open each device briefly. Opening a camera can block, "
                    "and the measurement needs real-hardware validation.",
                )
            )
        for camera in cameras:
            findings.extend(_fps_findings(camera, fps_measured=fps_measured))
        findings.extend(_bandwidth_findings(cameras))

    evidence = {
        "cameras": [
            {
                "name": camera.name,
                "device": camera.device,
                "width": camera.width,
                "height": camera.height,
                "requested_fps": camera.requested_fps,
                "actual_fps": camera.actual_fps,
                "pixel_format": camera.pixel_format,
                "usb_speed": camera.usb_speed,
                "hub_id": camera.hub_id,
                "estimated_bytes_per_second": round(estimate_bytes_per_second(camera)),
            }
            for camera in cameras
        ]
    }
    summary = f"{len(cameras)} camera(s) enumerated."
    return result_from_findings(
        check_id="cameras",
        title="Cameras, frame rate, and USB bandwidth",
        findings=findings,
        evidence=evidence,
        needs_real_hardware_validation=True,
        simulated=simulated,
        pass_summary=summary,
    )


def _fps_findings(camera: CameraInfo, *, fps_measured: bool) -> list[Finding]:
    if not fps_measured or camera.requested_fps is None or camera.actual_fps is None:
        return []
    label = f"{camera.name} ({camera.device})"
    ratio = camera.actual_fps / camera.requested_fps if camera.requested_fps else 1.0
    if ratio < 0.5:
        return [
            Finding(
                Status.FAIL,
                f"{label} delivered {camera.actual_fps:.1f} fps against a request of {camera.requested_fps:.0f}.",
                "LeRobot's OpenCV camera raises when the device does not accept the requested fps. "
                "Request MJPG at 640x480 and 30 fps, and put each camera on its own host port.",
            )
        ]
    if ratio < 0.9:
        return [
            Finding(
                Status.WARN,
                f"{label} delivered {camera.actual_fps:.1f} fps against a request of {camera.requested_fps:.0f}.",
                "Lower the requested fps or switch the pixel format to MJPG. Uncompressed YUYV at 720p fills a USB 2 bus.",
            )
        ]
    return [
        Finding(
            Status.PASS,
            f"{label} is {camera.width}x{camera.height} {camera.pixel_format} at {camera.actual_fps:.1f} fps.",
        )
    ]


def _bandwidth_findings(cameras: list[CameraInfo]) -> list[Finding]:
    grouped: dict[str, list[CameraInfo]] = defaultdict(list)
    for camera in cameras:
        grouped[camera.hub_id or "unknown"].append(camera)
    findings: list[Finding] = []
    for hub_id, group in grouped.items():
        total = sum(estimate_bytes_per_second(camera) for camera in group)
        speed = group[0].usb_speed
        budget, speed_name = budget_for(speed)
        share = total / budget if budget else 0
        names = ", ".join(camera.name for camera in group)
        if len(group) >= 3:
            findings.append(
                Finding(
                    Status.WARN,
                    f"{len(group)} cameras share hub {hub_id} ({names}). "
                    f"Estimated {total / 1_000_000:.1f} MB/s on {speed_name}.",
                    "LeRobot issue #1252: two cameras plus both arms on one cheap hub dropped servo sync-reads. "
                    "Give each camera its own host port and keep the arm boards off that hub.",
                )
            )
        elif share > 1:
            findings.append(
                Finding(
                    Status.FAIL,
                    f"Hub {hub_id} is over the {speed_name} budget used by this hint "
                    f"({total / 1_000_000:.1f} MB/s vs {budget / 1_000_000:.0f} MB/s) for {names}.",
                    "Drop resolution, switch to MJPG, or move a camera to another bus. The budget is a heuristic, not a USB analyzer trace.",
                )
            )
        elif share > 0.6:
            findings.append(
                Finding(
                    Status.WARN,
                    f"Hub {hub_id} is using about {share:.0%} of the {speed_name} budget in this hint ({names}).",
                    "Leave headroom. Servo boards on the same hub lose status packets when the cameras saturate it.",
                )
            )
        elif len(group) < 3:
            findings.append(
                Finding(
                    Status.PASS,
                    f"Hub {hub_id} estimated load is {total / 1_000_000:.1f} MB/s on {speed_name} for {names}.",
                )
            )
    return findings
