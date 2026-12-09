# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0

import json
from pathlib import Path

from so101_doctor.cli import main
from so101_doctor.report import load_report


def test_mock_check_writes_report_and_passes(tmp_path: Path, capsys) -> None:
    output = tmp_path / "out"
    code = main(["check", "--mock", "--output-dir", str(output)])
    captured = capsys.readouterr()
    assert code == 0
    assert "simulated" in captured.out.lower()
    markdown = (output / "report.md").read_text(encoding="utf-8")
    payload = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert "SIMULATED / MOCK" in markdown
    assert "has not been validated" in markdown
    assert payload["simulated"] is True
    assert payload["hardware_validation"].startswith("not performed")
    assert payload["summary"] == {"pass": 7, "warn": 0, "fail": 0}
    ids = [check["id"] for check in payload["checks"]]
    assert ids == [
        "environment",
        "serial_ports",
        "servo_bus",
        "calibration",
        "cameras",
        "dataset",
        "training",
    ]
    for check in payload["checks"]:
        assert check["simulated"] is True
    hardware = {check["id"]: check["needs_real_hardware_validation"] for check in payload["checks"]}
    assert hardware["servo_bus"] is True
    assert hardware["cameras"] is True
    assert hardware["serial_ports"] is True
    assert hardware["calibration"] is True
    assert hardware["dataset"] is False
    assert hardware["environment"] is False


def test_mock_issues_scenario_fails(tmp_path: Path) -> None:
    output = tmp_path / "out"
    code = main(["check", "--mock", "--scenario", "issues", "--output-dir", str(output)])
    assert code == 1
    report = load_report(output / "report.json")
    assert report.counts["fail"] >= 1
    assert report.simulated is True


def test_report_command_renders_markdown(tmp_path: Path, capsys) -> None:
    output = tmp_path / "out"
    assert main(["check", "--mock", "--output-dir", str(output)]) == 0
    rendered = tmp_path / "again.md"
    code = main(["report", "--input", str(output / "report.json"), "--output", str(rendered)])
    printed = capsys.readouterr().out
    assert code == 0
    assert "SIMULATED / MOCK" in printed
    assert rendered.read_text(encoding="utf-8") == printed or rendered.read_text(encoding="utf-8") in printed


def test_scenario_without_mock_is_rejected() -> None:
    assert main(["check", "--scenario", "issues"]) == 2
