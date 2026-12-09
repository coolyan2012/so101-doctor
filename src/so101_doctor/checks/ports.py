# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""USB serial enumeration and dialout / udev permission hints."""

from __future__ import annotations

from so101_doctor.models import CheckResult, Finding, SerialPortInfo, Status, result_from_findings

_DIALOUT_HINT = (
    "Add your user to the dialout group (`sudo usermod -aG dialout $USER`), log out, and log back in. "
    "A udev rule can match the board by idVendor/idProduct and set MODE=\"0660\", GROUP=\"dialout\". "
    "`lerobot-find-port` identifies which cable is which by unplugging; it does not check permissions."
)


def check_ports(
    ports: list[SerialPortInfo],
    *,
    simulated: bool = False,
    expect_pair: bool = True,
) -> CheckResult:
    candidates = [port for port in ports if port.usb_serial]
    findings: list[Finding] = []
    if not candidates:
        findings.append(
            Finding(
                Status.WARN,
                "No USB serial device was listed (ttyACM, ttyUSB, or a /dev/serial/by-id link).",
                "Plug in both arm boards and rerun. Use stable /dev/serial/by-id paths in the LeRobot config. "
                "`lerobot-find-port` prints the port that disappears when you unplug one board.",
            )
        )
    else:
        inaccessible = [port for port in candidates if not port.accessible]
        if inaccessible:
            names = ", ".join(port.device for port in inaccessible)
            findings.append(
                Finding(
                    Status.FAIL,
                    f"Serial device(s) exist and are not writable: {names}.",
                    _DIALOUT_HINT,
                )
            )
        elif any(port.dialout_member is False for port in candidates):
            findings.append(
                Finding(
                    Status.WARN,
                    "The serial device is writable for this process, and the login is not in the dialout group.",
                    _DIALOUT_HINT,
                )
            )
        missing_by_id = [port for port in candidates if port.accessible and not port.by_id]
        if missing_by_id and not inaccessible:
            names = ", ".join(port.device for port in missing_by_id)
            findings.append(
                Finding(
                    Status.WARN,
                    f"No /dev/serial/by-id symlink for {names}. ttyACM numbers change across reboots.",
                    "Point --robot.port and --teleop.port at the matching /dev/serial/by-id path.",
                )
            )
        if expect_pair and len(candidates) == 1 and candidates[0].accessible:
            findings.append(
                Finding(
                    Status.WARN,
                    f"Only one USB serial device is present ({candidates[0].device}). A leader and a follower need two ports.",
                    "Connect the second board. Confirm you did not assign the leader port in the follower config (Seeed's port-mapping step).",
                )
            )
        if len(candidates) >= 2 and all(port.accessible for port in candidates) and not any(
            finding.status is Status.FAIL for finding in findings
        ):
            described = ", ".join(
                f"{port.device} ({port.by_id or port.description or 'no by-id'})" for port in candidates
            )
            findings.append(
                Finding(
                    Status.PASS,
                    f"Found {len(candidates)} writable USB serial devices: {described}.",
                )
            )

    if not findings:
        findings.append(Finding(Status.PASS, "Serial port list looks usable."))

    evidence = {
        "ports": [
            {
                "device": port.device,
                "description": port.description,
                "hwid": port.hwid,
                "by_id": port.by_id,
                "accessible": port.accessible,
                "dialout_member": port.dialout_member,
                "usb_serial": port.usb_serial,
            }
            for port in candidates
        ]
    }
    summary = (
        f"{len(candidates)} USB serial device(s) listed."
        if any(item.status is Status.PASS for item in findings)
        else findings[0].message
    )
    return result_from_findings(
        check_id="serial_ports",
        title="USB serial ports and permissions",
        findings=findings,
        evidence=evidence,
        needs_real_hardware_validation=True,
        simulated=simulated,
        pass_summary=summary,
    )
