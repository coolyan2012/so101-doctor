# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Command line: `so101-doctor check` and `so101-doctor report`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from so101_doctor import __version__
from so101_doctor.models import Status
from so101_doctor.report import load_report, render_markdown, write_report
from so101_doctor.runner import DoctorConfig, run


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    namespace = parser.parse_args(args)
    if namespace.command == "check":
        return _cmd_check(namespace, args)
    if namespace.command == "report":
        return _cmd_report(namespace)
    parser.print_help()
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="so101-doctor",
        description=(
            "Diagnose common SO-100/SO-101 + LeRobot setup problems. "
            "Hardware-dependent results need a real arm; this build has not been validated on one. "
            "Use --mock to run every check on fixtures."
        ),
    )
    parser.add_argument("--version", action="version", version=f"so101-doctor {__version__}")
    sub = parser.add_subparsers(dest="command")

    check = sub.add_parser("check", help="Run every check and write Markdown and JSON reports.")
    check.add_argument("--mock", action="store_true", help="Use simulated fixtures. Required without an arm.")
    check.add_argument(
        "--scenario",
        choices=("healthy", "issues"),
        default="healthy",
        help="Fixture set used with --mock. 'issues' plants the common failures.",
    )
    check.add_argument("--output-dir", type=Path, default=Path("so101-doctor-out"))
    check.add_argument("--port", action="append", default=None, help="Serial port to probe. Repeat for each board.")
    check.add_argument(
        "--probe-servos",
        action="store_true",
        help="Open the serial port and run the read-only STS ping. Needs real-hardware validation.",
    )
    check.add_argument(
        "--probe-cameras",
        action="store_true",
        help="Open V4L2 devices and read the negotiated fps. Needs real-hardware validation.",
    )
    check.add_argument("--calibration-root", type=Path, default=None)
    check.add_argument("--leader-id", default="leader")
    check.add_argument("--follower-id", default="follower")
    check.add_argument("--leader-calibration", type=Path, default=None)
    check.add_argument("--follower-calibration", type=Path, default=None)
    check.add_argument("--dataset", type=Path, default=None)
    check.add_argument("--sync-reads", type=int, default=10)
    check.add_argument("--disk-path", type=Path, default=None)

    report = sub.add_parser("report", help="Render a Markdown report from a JSON report.")
    report.add_argument("--input", type=Path, default=Path("so101-doctor-out/report.json"))
    report.add_argument("--output", type=Path, default=None, help="Write Markdown here. Prints it as well.")
    return parser


def _cmd_check(namespace: argparse.Namespace, args: list[str]) -> int:
    if namespace.scenario != "healthy" and not namespace.mock:
        print("The --scenario flag is only used with --mock.", file=sys.stderr)
        return 2
    config = DoctorConfig(
        mock=namespace.mock,
        scenario=namespace.scenario,
        output_dir=namespace.output_dir,
        ports=namespace.port,
        probe_servos=namespace.probe_servos,
        probe_cameras=namespace.probe_cameras,
        calibration_root=namespace.calibration_root,
        leader_id=namespace.leader_id,
        follower_id=namespace.follower_id,
        leader_calibration=namespace.leader_calibration,
        follower_calibration=namespace.follower_calibration,
        dataset=namespace.dataset,
        sync_reads=namespace.sync_reads,
        disk_path=namespace.disk_path,
        command=["so101-doctor", *args],
    )
    report = run(config)
    md_path, json_path = write_report(report, namespace.output_dir)
    counts = report.counts
    print(
        f"{report.mode}: {counts['pass']} pass, {counts['warn']} warn, {counts['fail']} fail"
    )
    print(f"Markdown: {md_path}")
    print(f"JSON: {json_path}")
    if report.simulated:
        print("Results are simulated. No arm was contacted.")
    else:
        print("Live machine reads are included. Servo and camera probes still need real-hardware validation.")
    if any(check.status is Status.FAIL for check in report.checks):
        return 1
    return 0


def _cmd_report(namespace: argparse.Namespace) -> int:
    if not namespace.input.is_file():
        print(f"No JSON report at {namespace.input}. Run `so101-doctor check` first.", file=sys.stderr)
        return 2
    report = load_report(namespace.input)
    markdown = render_markdown(report)
    if namespace.output:
        namespace.output.parent.mkdir(parents=True, exist_ok=True)
        namespace.output.write_text(markdown, encoding="utf-8")
    sys.stdout.write(markdown)
    if not markdown.endswith("\n"):
        sys.stdout.write("\n")
    return 0
