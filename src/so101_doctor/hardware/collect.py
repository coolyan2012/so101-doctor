# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Collect snapshots from the local machine.

Port listing, package versions, disk space, and GPU query are ordinary local
reads. Opening a serial port or a camera is optional, read-only, and marked
needs-real-hardware-validation by the checks. Failures become empty snapshots
with a note rather than a traceback.
"""

from __future__ import annotations

import importlib
import os
import platform
import shutil
import subprocess
from pathlib import Path

from so101_doctor.constants import EXPECTED_BAUD_RATE, EXPECTED_SERVO_IDS
from so101_doctor.models import (
    CameraInfo,
    EnvironmentSnapshot,
    SerialPortInfo,
    ServoScan,
    TrainingSnapshot,
)

_BAUD_CANDIDATES = (1_000_000, 500_000, 115_200)


def collect_environment() -> EnvironmentSnapshot:
    return EnvironmentSnapshot(
        python=platform.python_version(),
        lerobot=_package_version("lerobot"),
        torch=_package_version("torch"),
        cuda_available=_cuda_available(),
        cuda_version=_cuda_version(),
        ffmpeg=_ffmpeg_version(),
        opencv=_package_version("cv2"),
    )


def collect_ports() -> list[SerialPortInfo]:
    dialout = _in_group("dialout")
    by_id = _by_id_map()
    discovered = _list_pyserial() or _list_dev_nodes()
    ports: list[SerialPortInfo] = []
    for device, description, hwid in discovered:
        ports.append(
            SerialPortInfo(
                device=device,
                description=description,
                hwid=hwid,
                by_id=by_id.get(device),
                accessible=_writable(device),
                dialout_member=dialout,
                usb_serial=_looks_like_usb_serial(device, hwid, description),
            )
        )
    return ports


def collect_servo_scan(
    ports: list[str],
    *,
    attempts: int,
    probe: bool,
) -> ServoScan:
    if not probe:
        return ServoScan(
            port=ports[0] if ports else "",
            baud_rate=EXPECTED_BAUD_RATE,
            ids_present=[],
            expected_ids=list(EXPECTED_SERVO_IDS),
            sync_reads=0,
            sync_read_failures=0,
            read_errors=0,
            opened=False,
            notes=[
                "Servo bus was not opened. Pass --probe-servos to run the read-only ping. "
                "That probe needs real-hardware validation."
            ],
        )
    if not ports:
        return ServoScan(
            port="",
            baud_rate=EXPECTED_BAUD_RATE,
            ids_present=[],
            expected_ids=list(EXPECTED_SERVO_IDS),
            sync_reads=0,
            sync_read_failures=0,
            read_errors=0,
            opened=False,
            notes=["--probe-servos was set and no --port was given, and no USB serial device was listed."],
        )
    try:
        import serial
    except ImportError:
        return ServoScan(
            port=ports[0],
            baud_rate=EXPECTED_BAUD_RATE,
            ids_present=[],
            expected_ids=list(EXPECTED_SERVO_IDS),
            sync_reads=0,
            sync_read_failures=0,
            read_errors=0,
            opened=False,
            notes=["pyserial is not installed. Install the optional serial extra: pip install 'so101-doctor[serial]'."],
        )

    from so101_doctor.checks.servo import select_baud_scan
    from so101_doctor.hardware.feetech import scan_bus

    scans: list[ServoScan] = []
    port = ports[0]
    for baud in _BAUD_CANDIDATES:
        try:
            with serial.Serial(port, baudrate=baud, timeout=0.05) as handle:
                transport = _SerialTransport(handle, port=port, baud_rate=baud)
                scans.append(scan_bus(transport, attempts=attempts))
        except Exception as exc:  # hardware probe must not crash the report
            scans.append(
                ServoScan(
                    port=port,
                    baud_rate=baud,
                    ids_present=[],
                    expected_ids=list(EXPECTED_SERVO_IDS),
                    sync_reads=0,
                    sync_read_failures=0,
                    read_errors=1,
                    opened=False,
                    notes=[f"Could not open {port} at {baud} baud ({type(exc).__name__}: {exc})."],
                )
            )
    chosen = select_baud_scan(scans)
    chosen.notes = [
        *chosen.notes,
        "needs real-hardware validation",
        f"Baud candidates tried: {', '.join(str(item) for item in _BAUD_CANDIDATES)}.",
    ]
    return chosen


def collect_cameras(*, probe: bool) -> tuple[list[CameraInfo], bool]:
    """Return cameras and whether fps was measured. Enumeration is best-effort."""
    cameras = _linux_video_nodes()
    if not probe:
        return cameras, False
    measured = _probe_with_opencv(cameras)
    return measured, True


def collect_training(disk_path: Path) -> TrainingSnapshot:
    name, memory = _nvidia_smi()
    cuda = _cuda_available()
    if memory is None and cuda:
        name, memory = _torch_vram()
    try:
        free = shutil.disk_usage(disk_path).free
    except OSError:
        free = 0
    return TrainingSnapshot(
        gpu_name=name,
        vram_mib=memory,
        disk_free_bytes=free,
        disk_path=str(disk_path),
        cuda_available=bool(cuda),
    )


class _SerialTransport:
    def __init__(self, handle: object, *, port: str, baud_rate: int) -> None:
        self._handle = handle
        self.port = port
        self.baud_rate = baud_rate

    def write(self, data: bytes) -> None:
        self._handle.write(data)  # type: ignore[attr-defined]
        self._handle.flush()  # type: ignore[attr-defined]

    def read(self, size: int) -> bytes:
        return bytes(self._handle.read(size))  # type: ignore[attr-defined]

    def reset_input(self) -> None:
        reset = getattr(self._handle, "reset_input_buffer", None)
        if reset:
            reset()


def parse_ffmpeg_version_line(line: str) -> str | None:
    parts = line.split()
    if len(parts) >= 3 and parts[0] == "ffmpeg":
        return parts[2]
    return None


def parse_nvidia_smi_line(line: str) -> tuple[str | None, int | None]:
    text = line.strip()
    if not text or text.startswith("NVIDIA-SMI"):
        return None, None
    if "," not in text:
        return None, None
    name, memory = text.split(",", 1)
    try:
        mib = int(float(memory.strip().split()[0]))
    except ValueError:
        return name.strip() or None, None
    return name.strip() or None, mib


def _package_version(name: str) -> str | None:
    try:
        module = importlib.import_module(name)
    except Exception:
        return None
    version = getattr(module, "__version__", None)
    return str(version) if version else "installed"


def _cuda_available() -> bool | None:
    try:
        import torch
    except Exception:
        return None
    try:
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _cuda_version() -> str | None:
    try:
        import torch
    except Exception:
        return None
    version = getattr(torch.version, "cuda", None)
    return str(version) if version else None


def _ffmpeg_version() -> str | None:
    binary = shutil.which("ffmpeg")
    if binary is None:
        return None
    try:
        completed = subprocess.run(
            [binary, "-version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "installed"
    first = completed.stdout.splitlines()[0] if completed.stdout else ""
    return parse_ffmpeg_version_line(first) or "installed"


def _in_group(name: str) -> bool | None:
    try:
        import grp
    except ImportError:
        return None
    try:
        wanted = grp.getgrnam(name).gr_gid
    except KeyError:
        return None
    groups = set(os.getgroups())
    groups.add(os.getgid())
    return wanted in groups


def _writable(device: str) -> bool:
    if not device.startswith("/dev/") and not device.startswith("COM"):
        return False
    return os.access(device, os.R_OK | os.W_OK)


def _by_id_map() -> dict[str, str]:
    root = Path("/dev/serial/by-id")
    mapping: dict[str, str] = {}
    if not root.is_dir():
        return mapping
    for entry in root.iterdir():
        try:
            target = str(entry.resolve())
        except OSError:
            continue
        mapping[target] = str(entry)
    return mapping


def _list_pyserial() -> list[tuple[str, str, str]]:
    try:
        from serial.tools import list_ports
    except Exception:
        return []
    found: list[tuple[str, str, str]] = []
    for port in list_ports.comports():
        found.append((port.device, port.description or "", port.hwid or ""))
    return found


def _list_dev_nodes() -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []
    dev = Path("/dev")
    if not dev.is_dir():
        return found
    for pattern in ("ttyACM*", "ttyUSB*", "cu.usbmodem*", "cu.usbserial*"):
        for path in sorted(dev.glob(pattern)):
            found.append((str(path), path.name, ""))
    return found


def _looks_like_usb_serial(device: str, hwid: str, description: str) -> bool:
    blob = f"{device} {hwid} {description}".lower()
    markers = ("ttyacm", "ttyusb", "usbmodem", "usbserial", "usb", "feetech", "waveshare", "wch", "ch340", "ftdi")
    return any(marker in blob for marker in markers)


def _linux_video_nodes() -> list[CameraInfo]:
    root = Path("/dev")
    cameras: list[CameraInfo] = []
    if not root.is_dir():
        return cameras
    for node in sorted(root.glob("video*")):
        name = node.name
        sysfs = Path("/sys/class/video4linux") / name
        label = _read_text(sysfs / "name") or name
        cameras.append(
            CameraInfo(
                name=label,
                device=str(node),
                width=0,
                height=0,
                requested_fps=None,
                actual_fps=None,
                pixel_format="unknown",
                usb_speed=_usb_speed(sysfs),
                hub_id=_usb_hub(sysfs) or "unknown",
            )
        )
    return cameras


def _probe_with_opencv(cameras: list[CameraInfo]) -> list[CameraInfo]:
    try:
        import cv2
    except Exception:
        return cameras
    probed: list[CameraInfo] = []
    for camera in cameras:
        index = camera.device
        capture = cv2.VideoCapture(index)
        if not capture.isOpened():
            probed.append(camera)
            continue
        requested = 30.0
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        capture.set(cv2.CAP_PROP_FPS, requested)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        actual = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        fourcc = int(capture.get(cv2.CAP_PROP_FOURCC) or 0)
        capture.release()
        probed.append(
            CameraInfo(
                name=camera.name,
                device=camera.device,
                width=width or camera.width,
                height=height or camera.height,
                requested_fps=requested,
                actual_fps=actual or None,
                pixel_format=_fourcc(fourcc),
                usb_speed=camera.usb_speed,
                hub_id=camera.hub_id,
            )
        )
    return probed


def _fourcc(value: int) -> str:
    if value <= 0:
        return "unknown"
    chars = [chr((value >> (8 * index)) & 0xFF) for index in range(4)]
    text = "".join(chars).strip("\x00")
    return text or "unknown"


def _usb_speed(sysfs: Path) -> str:
    device = sysfs / "device"
    for _ in range(6):
        speed = _read_text(device / "speed")
        if speed in {"480", "12", "1.5"}:
            return "usb2"
        if speed in {"5000", "10000", "20000"}:
            return "usb3"
        parent = device / ".."
        if not parent.exists():
            break
        device = parent.resolve()
    return "usb2"


def _usb_hub(sysfs: Path) -> str | None:
    device = sysfs / "device"
    try:
        resolved = device.resolve()
    except OSError:
        return None
    parts = resolved.parts
    for part in parts:
        if part.count("-") >= 1 and part.replace(".", "").replace("-", "").isdigit():
            return part.split(".")[0]
    return None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _nvidia_smi() -> tuple[str | None, int | None]:
    binary = shutil.which("nvidia-smi")
    if binary is None:
        return None, None
    try:
        completed = subprocess.run(
            [
                binary,
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    for line in completed.stdout.splitlines():
        name, memory = parse_nvidia_smi_line(line)
        if name or memory is not None:
            return name, memory
    return None, None


def _torch_vram() -> tuple[str | None, int | None]:
    try:
        import torch
    except Exception:
        return None, None
    try:
        if not torch.cuda.is_available():
            return None, None
        index = 0
        name = str(torch.cuda.get_device_name(index))
        props = torch.cuda.get_device_properties(index)
        total = getattr(props, "total_memory", 0)
        return name, int(total // (1024 * 1024))
    except Exception:
        return None, None
