# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Markdown and JSON rendering for a doctor report."""

from __future__ import annotations

import json
from pathlib import Path

from so101_doctor.constants import SIMULATED_BANNER
from so101_doctor.models import Report, Status


def render_markdown(report: Report) -> str:
    counts = report.counts
    lines: list[str] = [
        f"# {report.tool} report",
        "",
        report.disclaimer,
        "",
    ]
    if report.simulated:
        lines.extend([f"> {SIMULATED_BANNER}", ""])
    lines.extend(
        [
            f"- Mode: `{report.mode}`",
            f"- Generated: {report.generated_at}",
            f"- Hardware validation: {report.hardware_validation}",
            f"- Results: {counts['pass']} pass, {counts['warn']} warn, {counts['fail']} fail",
            "",
        ]
    )
    if report.command:
        lines.extend(["```", " ".join(report.command), "```", ""])

    lines.append("## Checks")
    lines.append("")
    for check in report.checks:
        label = check.status.value.upper()
        lines.append(f"### {check.title} — {label}")
        lines.append("")
        lines.append(check.summary)
        lines.append("")
        if check.simulated:
            lines.append("- Source: **simulated / mock**")
        if check.needs_real_hardware_validation:
            lines.append("- **needs real-hardware validation**")
        if check.fix_hint and check.status is not Status.PASS:
            lines.append(f"- Fix: {check.fix_hint}")
        lines.append("")
        if check.findings:
            lines.append("| Status | Detail |")
            lines.append("| --- | --- |")
            for finding in check.findings:
                detail = finding.message.replace("|", "\\|").replace("\n", " ")
                lines.append(f"| {finding.status.value} | {detail} |")
            lines.append("")
    lines.append("## Limits")
    lines.append("")
    lines.append(
        "File and environment checks read this machine. Servo IDs, sync-read rates, "
        "camera frame rates, and leader/follower physical zeros need an arm and cameras "
        "before they mean anything. A passing mock run only shows that the CLI executed."
    )
    lines.append("")
    return "\n".join(lines)


def write_report(report: Report, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "report.json"
    md_path = output_dir / "report.md"
    json_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return md_path, json_path


def load_report(path: Path) -> Report:
    from so101_doctor.models import report_from_dict

    payload = json.loads(path.read_text(encoding="utf-8"))
    return report_from_dict(payload)
