# SO-101 Doctor

SO-101 Doctor is a small Apache-2.0 command-line tool for PlayYan Robotics Lab, Yan Xia's personal robotics side project. It looks for the setup problems that show up over and over on SO-100 and SO-101 arms (a leader, a follower, and Feetech STS3215 servos on a serial bus) when those arms are driven by [Hugging Face LeRobot](https://github.com/huggingface/lerobot).

It prints **pass**, **warn**, or **fail** for each check, with a concrete fix hint, and it writes a Markdown report and a JSON report.

This repository does not vendor LeRobot. LeRobot is Apache-2.0. Seeed Studio's SO-ARM docs are their own. Nothing here is an employer project.

## What this version has not done

**No SO-100 or SO-101 arm was connected while this tool was written or tested.** PlayYan Robotics Lab does not have an arm on this bench yet.

- `so101-doctor check --mock` runs every check on **simulated fixtures**. The report says `SIMULATED / MOCK`. Those results are not a diagnosis of anyone's robot.
- A run without `--mock` reads this computer: Python packages, disk space, GPU query, calibration JSON, dataset files, and (only if you ask) a serial port or a camera. The serial and camera probes are **needs real-hardware validation**. They have not been confirmed against an STS3215 or a UVC camera.
- A passing report, mock or live, does not mean an arm is safe to enable torque on.

## Install

Requires Python 3.10 or newer for the doctor itself. LeRobot 0.7 requires Python 3.12; the environment check will say so.

```bash
pip install -e ".[dev]"
# optional, only if you open a real serial port:
pip install -e ".[serial]"
# optional, only if you want parquet row and timestamp checks on a real dataset:
pip install -e ".[dataset]"
```

```bash
so101-doctor check --mock
so101-doctor report
```

`check` writes `so101-doctor-out/report.md` and `so101-doctor-out/report.json`. `report` renders Markdown from that JSON (or from `--input`).

Exit status is `0` when nothing failed, `1` when any check failed, and `2` when the command line is wrong. Warnings do not fail the process.

## Checks

| Check | What it looks at | Hardware? |
| --- | --- | --- |
| Environment | Python, LeRobot version, torch, CUDA, ffmpeg, OpenCV | No. `lerobot-info` already prints this stack. |
| Serial ports | `ttyACM` / `ttyUSB` / `by-id`, write permission, `dialout` | Listing is local. Deciding which port is the leader needs the boards. **needs real-hardware validation** |
| Servo bus | IDs 1–6, duplicate replies, baud, sync-read failure rate | **needs real-hardware validation**. Read-only. Off unless you pass `--probe-servos`. |
| Calibration | Missing file, legacy path, wrong robot id, motor id, homing offset range, wrist_roll full-turn agreement, leader/follower offset gap | The JSON is software. The physical wrist zero **needs real-hardware validation**. |
| Cameras | Device list, resolution, actual vs requested fps, USB hub budget | **needs real-hardware validation**. fps is measured only with `--probe-cameras`. |
| Dataset | `codebase_version`, row count vs `total_frames`, timestamp gaps and duplicates, missing mp4s, container fps | No arm. Row checks need `pyarrow` on a real dataset. |
| Training | GPU memory and free disk | No arm. |

The eighth surface is the report itself: `so101-doctor report`.

### Mock scenarios

`--mock` defaults to `--scenario healthy`, which is a clean simulated bench and should pass.

```bash
so101-doctor check --mock --scenario issues --output-dir /tmp/so101-issues
```

`issues` plants the failures discussed in the feasibility notes: Python 3.10, LeRobot 0.5.1, a port that is not writable, duplicate servo IDs at 115200 baud, a high sync-read failure rate, a legacy calibration path, an out-of-range wrist offset, a v2.1 dataset, and a small GPU disk. It is still a simulation.

### Useful live flags

```bash
so101-doctor check \
  --leader-id my_leader \
  --follower-id my_follower \
  --dataset ~/datasets/so101_demo \
  --output-dir so101-doctor-out
```

```bash
so101-doctor check --probe-servos --port /dev/ttyACM0 --probe-cameras
```

`--probe-servos` opens the port read-only, pings at 1_000_000, 500_000, and 115_200 baud, and samples `Present_Position` sync-reads. It does not write IDs, baud, or torque. The STS register address it uses (Present_Position = 56) comes from the public STS3215 memory map and **has not been checked on an arm**. If the probe and `lerobot-setup-motors` disagree, trust LeRobot and treat this probe as experimental.

Calibration files are read from `$HF_LEROBOT_CALIBRATION` or `~/.cache/huggingface/lerobot/calibration`, which is where LeRobot 0.7 looks:

- follower: `robots/so_follower/<id>.json`
- leader: `teleoperators/so_leader/<id>.json`

Pass `--leader-calibration` and `--follower-calibration` to point at files directly. The tool never rewrites them.

## What LeRobot already does

Use those tools for anything interactive. This doctor only aggregates non-interactive checks and file inspection.

- `lerobot-info` — versions, CUDA, ffmpeg
- `lerobot-find-port` — which tty disappears when you unplug a board
- `lerobot-setup-motors` — assign IDs and the 1_000_000 baud rate, one servo at a time
- `lerobot-calibrate` — write a calibration, including the wrist pose
- `lerobot-find-cameras` — open OpenCV or RealSense devices and save a frame
- `python -m lerobot.scripts.convert_dataset_v21_to_v30` — dataset layout upgrade

Details and the version traps are in [FEASIBILITY.md](FEASIBILITY.md).

## Limits

- Leader/follower homing numbers are a **file heuristic**. On Feetech, the stored offset is essentially "raw position at the pose you held, minus 2047". Two arms can share a physical zero with different integers, and they can share integers with different zeros. A large gap is a reason to pose both grippers the same way and recalibrate, not a proof they are wrong.
- Sync-read "no status packet" is usually power or a loose cable (Seeed calls out the short lead between joints 4 and 5) or a hub shared with cameras (LeRobot issue #1252). Software can count the failures. It cannot see the LED.
- USB bandwidth is a budget hint (USB 2 ≈ 30 MB/s practical, MJPG estimated, YUYV counted as 2 bytes per pixel). It is not a bus trace.
- Dataset timestamp checks understand v3.0 concatenated parquet and notice v2.1 so they can point at the converter. They do not replace LeRobot's dataset reader.

## Development

```bash
pip install -e ".[dev]"
pytest
```

Tests use fixtures and a scripted serial transport. They do not open hardware.

## License

Apache License 2.0. Copyright 2026 Yan Xia.

## Need hands-on help?

If the report doesn't get your arm working, I offer paid troubleshooting for SO-100/SO-101 + LeRobot setups:

- **Report review (~$75):** send your `so101-doctor` JSON report plus photos of the servo LEDs and calibration pose; you get a written diagnosis and fix steps.
- **Remote session (~$180, 45 min):** live video debugging of servo bus, calibration, cameras or the teleop → recording → ACT/SmolVLA training pipeline.

No guarantees on training success rates. Contact: coolyan2012@gmail.com or [@coolyan2012](https://x.com/coolyan2012) on X. Blog: https://coolyan2012.github.io
