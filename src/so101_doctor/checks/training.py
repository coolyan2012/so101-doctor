# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""GPU memory and free disk for a local training run."""

from __future__ import annotations

from so101_doctor.constants import DISK_FAIL_BYTES, DISK_WARN_BYTES, VRAM_FAIL_MIB, VRAM_WARN_MIB
from so101_doctor.models import CheckResult, Finding, Status, TrainingSnapshot, result_from_findings, snapshot_evidence


def check_training(snapshot: TrainingSnapshot, *, simulated: bool = False) -> CheckResult:
    findings: list[Finding] = []
    if not snapshot.cuda_available or snapshot.vram_mib is None:
        findings.append(
            Finding(
                Status.WARN,
                "No GPU memory figure is available.",
                "Image policies (ACT, diffusion) on SO-101 cameras are practical on an 8 GiB or larger GPU. "
                "CPU training still runs. `lerobot-info` prints the GPU name when torch can see CUDA.",
            )
        )
    elif snapshot.vram_mib < VRAM_FAIL_MIB:
        findings.append(
            Finding(
                Status.FAIL,
                f"{snapshot.gpu_name or 'GPU'} reports {snapshot.vram_mib} MiB, under {VRAM_FAIL_MIB} MiB.",
                "Use a GPU with at least 8 GiB for two-camera fine-tunes, or train a state-only policy and lower the image resolution.",
            )
        )
    elif snapshot.vram_mib < VRAM_WARN_MIB:
        findings.append(
            Finding(
                Status.WARN,
                f"{snapshot.gpu_name or 'GPU'} reports {snapshot.vram_mib} MiB, under {VRAM_WARN_MIB} MiB.",
                "Reduce batch size and image resolution. 8 GiB is a comfortable floor for the usual SO-101 image policies.",
            )
        )
    else:
        findings.append(
            Finding(
                Status.PASS,
                f"{snapshot.gpu_name or 'GPU'} reports {snapshot.vram_mib} MiB.",
            )
        )

    free_gib = snapshot.disk_free_bytes / (1024**3)
    if snapshot.disk_free_bytes < DISK_FAIL_BYTES:
        findings.append(
            Finding(
                Status.FAIL,
                f"Only {free_gib:.1f} GiB free on {snapshot.disk_path}.",
                "Free at least 20 GiB. A few episodes of two-camera video plus checkpoints fill a small disk.",
            )
        )
    elif snapshot.disk_free_bytes < DISK_WARN_BYTES:
        findings.append(
            Finding(
                Status.WARN,
                f"{free_gib:.1f} GiB free on {snapshot.disk_path}, under 20 GiB.",
                "Leave 20 GiB free before a record-and-train session.",
            )
        )
    else:
        findings.append(
            Finding(Status.PASS, f"{free_gib:.1f} GiB free on {snapshot.disk_path}.")
        )

    return result_from_findings(
        check_id="training",
        title="Training environment",
        findings=findings,
        evidence=snapshot_evidence(snapshot),
        needs_real_hardware_validation=False,
        simulated=simulated,
        pass_summary=(
            f"Training headroom: {snapshot.vram_mib} MiB VRAM, {free_gib:.1f} GiB free disk."
        ),
    )
