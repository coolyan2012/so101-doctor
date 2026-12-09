# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Local LeRobot dataset integrity: versions, frames, timestamps, videos, fps."""

from __future__ import annotations

import json
from pathlib import Path

from so101_doctor.constants import DATASET_CODEBASE_VERSION
from so101_doctor.models import (
    CheckResult,
    DatasetView,
    EpisodeFrames,
    Finding,
    Status,
    result_from_findings,
)

_CONVERT_HINT = (
    "LeRobot 0.7 reads codebase_version v3.0 and rejects v2.1. Convert with "
    "`python -m lerobot.scripts.convert_dataset_v21_to_v30 --repo-id=<repo>`. "
    "v2.1 stores meta/episodes.jsonl and one parquet/mp4 per episode. "
    "v3.0 stores meta/tasks.parquet, meta/episodes/chunk-*/file-*.parquet, "
    "and concatenated data/chunk-*/file-*.parquet plus videos/<key>/chunk-*/file-*.mp4."
)


def check_dataset(view: DatasetView | None, *, simulated: bool = False) -> CheckResult:
    if view is None:
        return result_from_findings(
            check_id="dataset",
            title="Local dataset integrity",
            findings=[
                Finding(
                    Status.WARN,
                    "No dataset path was given, so frame and video checks were skipped.",
                    "Pass --dataset /path/to/local_dataset (the directory that contains meta/info.json).",
                )
            ],
            evidence={"skipped": True},
            needs_real_hardware_validation=False,
            simulated=simulated,
            pass_summary="Dataset check skipped.",
        )

    findings: list[Finding] = []
    if view.load_error:
        findings.append(
            Finding(Status.FAIL, view.load_error, "Point --dataset at a local LeRobot dataset root.")
        )
    else:
        findings.extend(_version_findings(view))
        findings.extend(_frame_findings(view))
        findings.extend(_timestamp_findings(view))
        findings.extend(_video_findings(view))

    evidence = {
        "root": view.root,
        "codebase_version": view.codebase_version,
        "fps": view.fps,
        "total_frames": view.total_frames,
        "total_episodes": view.total_episodes,
        "row_count": view.row_count,
        "row_checks_skipped": view.row_checks_skipped,
        "video_keys": view.video_keys,
        "missing_videos": view.missing_videos,
        "video_fps": view.video_fps,
        "episodes_loaded": None if view.episodes is None else len(view.episodes),
    }
    summary = (
        f"Dataset {view.root} version {view.codebase_version} "
        f"fps {view.fps} frames {view.total_frames}."
    )
    return result_from_findings(
        check_id="dataset",
        title="Local dataset integrity",
        findings=findings,
        evidence=evidence,
        needs_real_hardware_validation=False,
        simulated=simulated,
        pass_summary=summary,
    )


def load_dataset(root: Path) -> DatasetView:
    info_path = root / "meta" / "info.json"
    if not info_path.is_file():
        return DatasetView(
            root=str(root),
            codebase_version=None,
            fps=None,
            total_frames=None,
            total_episodes=None,
            video_keys=[],
            missing_videos=[],
            present_videos=[],
            video_fps={},
            episodes=None,
            row_count=None,
            load_error=f"No meta/info.json under {root}.",
        )
    try:
        info = json.loads(info_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return DatasetView(
            root=str(root),
            codebase_version=None,
            fps=None,
            total_frames=None,
            total_episodes=None,
            video_keys=[],
            missing_videos=[],
            present_videos=[],
            video_fps={},
            episodes=None,
            row_count=None,
            load_error=f"meta/info.json is not valid JSON ({exc}).",
        )
    if not isinstance(info, dict):
        return DatasetView(
            root=str(root),
            codebase_version=None,
            fps=None,
            total_frames=None,
            total_episodes=None,
            video_keys=[],
            missing_videos=[],
            present_videos=[],
            video_fps={},
            episodes=None,
            row_count=None,
            load_error="meta/info.json must be a JSON object.",
        )

    features = info.get("features") if isinstance(info.get("features"), dict) else {}
    video_keys = [
        key
        for key, spec in features.items()
        if isinstance(spec, dict) and spec.get("dtype") == "video"
    ]
    version = info.get("codebase_version")
    version_text = str(version) if version is not None else None
    present, missing = _video_files(root, video_keys, version_text)
    episodes, row_count, skipped = _read_rows(root, version_text)
    video_fps = {key: _probe_video_fps(root, key, version_text) for key in video_keys}
    fps = _as_int(info.get("fps"))
    return DatasetView(
        root=str(root),
        codebase_version=version_text,
        fps=fps,
        total_frames=_as_int(info.get("total_frames")),
        total_episodes=_as_int(info.get("total_episodes")),
        video_keys=video_keys,
        missing_videos=missing,
        present_videos=present,
        video_fps=video_fps,
        episodes=episodes,
        row_count=row_count,
        row_checks_skipped=skipped,
    )


def analyze_timestamps(episodes: list[EpisodeFrames], fps: int) -> list[Finding]:
    findings: list[Finding] = []
    if fps <= 0:
        return [Finding(Status.FAIL, f"Dataset fps is {fps}.", "Set a positive fps in meta/info.json.")]
    expected = 1.0 / fps
    duplicates = 0
    reversals = 0
    warn_gaps = 0
    fail_gaps = 0
    worst_gap = 0.0
    for episode in episodes:
        stamps = episode.timestamps
        for earlier, later in zip(stamps, stamps[1:]):
            delta = later - earlier
            if delta == 0:
                duplicates += 1
            elif delta < 0:
                reversals += 1
            elif delta > 5 * expected:
                fail_gaps += 1
                worst_gap = max(worst_gap, delta)
            elif delta > 2.5 * expected:
                warn_gaps += 1
                worst_gap = max(worst_gap, delta)
    if reversals:
        findings.append(
            Finding(
                Status.FAIL,
                f"{reversals} timestamp step(s) go backwards inside an episode.",
                "Timestamps in v3.0 are episode-relative seconds and should increase. Re-record the episode.",
            )
        )
    if duplicates:
        findings.append(
            Finding(
                Status.FAIL,
                f"{duplicates} duplicate timestamp step(s) inside an episode.",
                "Two frames share a timestamp. Check the recorder loop and drop the duplicate rows before training.",
            )
        )
    if fail_gaps:
        findings.append(
            Finding(
                Status.FAIL,
                f"{fail_gaps} timestamp gap(s) longer than 5 frames (worst {worst_gap:.3f}s at {fps} fps).",
                "A gap this long usually means a dropped recording loop or a paused episode that was concatenated. "
                "Split or drop that episode.",
            )
        )
    elif warn_gaps:
        findings.append(
            Finding(
                Status.WARN,
                f"{warn_gaps} timestamp gap(s) longer than 2.5 frames (worst {worst_gap:.3f}s at {fps} fps).",
                "Inspect those episodes. A single missed frame is common; a run of them desynchronizes video and actions.",
            )
        )
    if not findings:
        findings.append(Finding(Status.PASS, "Episode timestamps increase without duplicate steps or long gaps."))
    return findings


def _version_findings(view: DatasetView) -> list[Finding]:
    version = view.codebase_version or ""
    if version == DATASET_CODEBASE_VERSION:
        return [Finding(Status.PASS, f"codebase_version is {DATASET_CODEBASE_VERSION}.")]
    if version.startswith("v2.1") or version.startswith("v2"):
        return [
            Finding(
                Status.FAIL,
                f"Dataset codebase_version is {version}. LeRobot 0.7 expects {DATASET_CODEBASE_VERSION} and rejects v2.1.",
                _CONVERT_HINT,
            )
        ]
    if version == "":
        return [
            Finding(
                Status.FAIL,
                "meta/info.json has no codebase_version.",
                "Write codebase_version v3.0 after converting, and tag the Hub repo with that version.",
            )
        ]
    return [
        Finding(
            Status.WARN,
            f"codebase_version {version} is neither {DATASET_CODEBASE_VERSION} nor the known v2.1 layout.",
            "Open the dataset with the LeRobot version that wrote it. This doctor describes the v3.0 layout.",
        )
    ]


def _frame_findings(view: DatasetView) -> list[Finding]:
    if view.row_checks_skipped:
        return [
            Finding(
                Status.WARN,
                view.row_checks_skipped,
                "Install pyarrow to count parquet rows and timestamp gaps. File layout checks still run.",
            )
        ]
    if view.row_count is None or view.total_frames is None:
        return [
            Finding(
                Status.WARN,
                "Frame count was not compared because total_frames or the parquet rows were missing.",
                "Record with LeRobot so meta/info.json total_frames matches the data files.",
            )
        ]
    if view.row_count != view.total_frames:
        return [
            Finding(
                Status.FAIL,
                f"Parquet rows ({view.row_count}) do not match info.json total_frames ({view.total_frames}).",
                "v3.0 packs many episodes into data/chunk-000/file-000.parquet, so count rows, not files. "
                "Rewrite info.json from a fresh record or finish the episode writer so the counters flush.",
            )
        ]
    return [
        Finding(
            Status.PASS,
            f"Parquet row count matches total_frames ({view.total_frames}).",
        )
    ]


def _timestamp_findings(view: DatasetView) -> list[Finding]:
    if view.fps is None or view.row_checks_skipped:
        return []
    if view.episodes is None:
        if view.row_count:
            return [
                Finding(
                    Status.WARN,
                    "Parquet rows were counted and no timestamp column was found, so gap checks were skipped.",
                    "LeRobot datasets store a float timestamp column. Rewrite the data files with the standard recorder.",
                )
            ]
        return []
    return analyze_timestamps(view.episodes, view.fps)


def _video_findings(view: DatasetView) -> list[Finding]:
    findings: list[Finding] = []
    if view.video_keys and view.missing_videos:
        findings.append(
            Finding(
                Status.FAIL,
                "Missing video files: " + ", ".join(view.missing_videos),
                "Re-encode or re-record. v3.0 looks for videos/<camera>/chunk-000/file-000.mp4. "
                "v2.1 looks for videos/chunk-000/<camera>/episode_000000.mp4.",
            )
        )
    elif view.video_keys:
        findings.append(
            Finding(Status.PASS, f"Video files exist for {', '.join(view.video_keys)}.")
        )
    if view.fps is not None:
        for key, measured in view.video_fps.items():
            if measured is None:
                continue
            delta = abs(measured - view.fps)
            if delta > 5:
                findings.append(
                    Finding(
                        Status.FAIL,
                        f"Video {key} reports {measured:.2f} fps and info.json says {view.fps}.",
                        "Re-encode the mp4 at the dataset fps. Training samples frames by timestamp.",
                    )
                )
            elif delta > 1:
                findings.append(
                    Finding(
                        Status.WARN,
                        f"Video {key} reports {measured:.2f} fps and info.json says {view.fps}.",
                        "Check the encoder. A one-fps drift usually means the container metadata, not the images.",
                    )
                )
            else:
                findings.append(
                    Finding(Status.PASS, f"Video {key} fps {measured:.2f} matches info.json ({view.fps}).")
                )
    return findings


def _video_files(root: Path, keys: list[str], version: str | None) -> tuple[list[str], list[str]]:
    present: list[str] = []
    missing: list[str] = []
    legacy = bool(version) and version.startswith("v2")
    for key in keys:
        if legacy:
            relative = f"videos/chunk-000/{key}/episode_000000.mp4"
        else:
            relative = f"videos/{key}/chunk-000/file-000.mp4"
        if (root / relative).is_file():
            present.append(relative)
        else:
            missing.append(relative)
    return present, missing


def _read_rows(
    root: Path, version: str | None
) -> tuple[list[EpisodeFrames] | None, int | None, str | None]:
    files = _data_files(root, version)
    if not files:
        return [], 0, None
    try:
        import pyarrow.parquet as pq
    except ImportError:
        return None, None, "pyarrow is not installed, so parquet row counts and timestamps were not read."
    episodes: dict[int, list[float]] = {}
    rows = 0
    saw_timestamp = False
    for path in files:
        columns = _existing_columns(path, ["timestamp", "episode_index"])
        if not columns:
            rows += pq.read_metadata(path).num_rows
            continue
        table = pq.read_table(path, columns=columns)
        payload = table.to_pydict()
        timestamps = payload.get("timestamp") or []
        if "timestamp" in payload:
            saw_timestamp = True
        episode_index = payload.get("episode_index")
        rows += table.num_rows
        for index, stamp in enumerate(timestamps):
            episode = 0
            if episode_index is not None:
                raw = episode_index[index]
                episode = int(raw[0] if isinstance(raw, (list, tuple)) else raw)
            value = float(stamp[0] if isinstance(stamp, (list, tuple)) else stamp)
            episodes.setdefault(episode, []).append(value)
    if rows and not saw_timestamp:
        return None, rows, None
    ordered = [EpisodeFrames(episode_index=key, timestamps=episodes[key]) for key in sorted(episodes)]
    return ordered, rows, None


def _existing_columns(path: Path, wanted: list[str]) -> list[str]:
    import pyarrow.parquet as pq

    have = set(pq.read_schema(path).names)
    return [name for name in wanted if name in have]


def _data_files(root: Path, version: str | None) -> list[Path]:
    data = root / "data"
    if not data.is_dir():
        return []
    files = sorted(data.rglob("*.parquet"))
    if version and version.startswith("v2"):
        return files
    return files


def _probe_video_fps(root: Path, key: str, version: str | None) -> float | None:
    legacy = bool(version) and version.startswith("v2")
    relative = (
        f"videos/chunk-000/{key}/episode_000000.mp4"
        if legacy
        else f"videos/{key}/chunk-000/file-000.mp4"
    )
    path = root / relative
    if not path.is_file():
        return None
    return _ffprobe_fps(path)


def _ffprobe_fps(path: Path) -> float | None:
    import shutil
    import subprocess

    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return None
    try:
        completed = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=r_frame_rate",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return _parse_rate(completed.stdout.strip())


def _parse_rate(text: str) -> float | None:
    if not text:
        return None
    token = text.splitlines()[0].strip()
    if "/" in token:
        num, den = token.split("/", 1)
        try:
            denominator = float(den)
            if denominator == 0:
                return None
            return float(num) / denominator
        except ValueError:
            return None
    try:
        return float(token)
    except ValueError:
        return None


def _as_int(value: object) -> int | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
