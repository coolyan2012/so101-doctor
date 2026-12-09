# Feasibility study: SO-101 Doctor

Date of the code read: 2026-12-09. Upstream was `huggingface/lerobot` `main`, package version **0.7.1** (`requires-python >= 3.12`). This note is about whether a small diagnostic CLI can catch the failures people actually hit on SO-100 / SO-101 arms, and what it should refuse to pretend.

PlayYan Robotics Lab does not have an arm. Nothing below was confirmed by moving a servo. Where a check needs the hardware, the CLI says **needs real-hardware validation**.

## Sources

Read from current LeRobot `main` (not copied into this repo):

- `src/lerobot/motors/motors_bus.py` — `MotorCalibration`, `SerialMotorsBus.default_baudrate = 1_000_000`, `record_calibration`, `set_half_turn_homings`, the ±2047 clamp, `sync_read`, `is_calibrated` (matches by joint name, not by motor id).
- `src/lerobot/motors/feetech/feetech.py` — `FeetechMotorsBus` is a deprecated alias of `SerialMotorsBus`. rustypot owns the control tables.
- `src/lerobot/robots/so_follower/so_follower.py` and `config_so_follower.py` — six STS3215s, `wrist_roll` passed as `full_turn_motors`, `num_read_retries = 2`, gripper torque capped at connect.
- `src/lerobot/teleoperators/so_leader/so_leader.py` and `config_so_leader.py` — same joint map; CLI types `so101_leader` / `so100_leader`; class `name` is `so_leader`.
- `src/lerobot/robots/robot.py` and `src/lerobot/teleoperators/teleoperator.py` — calibration path.
- `src/lerobot/utils/constants.py` — `HF_LEROBOT_CALIBRATION`, and `LEROBOT_HOME` now raises.
- `src/lerobot/scripts/lerobot_info.py`, `lerobot_find_port.py`, `lerobot_find_cameras.py`, `lerobot_setup_motors.py`.
- `src/lerobot/datasets/utils.py` and `dataset_metadata.py` — `codebase_version` v3.0, v2.1 is a hard incompatibility.
- `src/lerobot/cameras/opencv/camera_opencv.py` — requested fps must match the device or connect raises.

Public reports:

- [LeRobot issue #3193](https://github.com/huggingface/lerobot/issues/3193), closed 2026-04-14 as fixed in #3373. The crash (`Magnitude … exceeds 2047`, sign bit 11) is what that close covers. Later comments (June and August 2026) say the leader/follower wrist zero is still a procedure problem: the pose at the moment calibration starts *is* the wrist zero, and at least one Seeed arm's encoder middle was not 2048 until it was recentered in Seeed's RoboController tool.
- [LeRobot issue #1252](https://github.com/huggingface/lerobot/issues/1252), still open as of the last update in the thread: `Failed to sync read 'Present_Position' … There is no status packet`. Reproduced on SO-101. A cheap USB hub shared by two cameras and both arms made it much worse. The 0.4-era workaround was `num_retry=3` (people went as high as 5). Current SO follower config already retries twice.
- [LeRobot issue #3131](https://github.com/huggingface/lerobot/issues/3131): the same sync-read failure during teleop, including `Incorrect status packet`, eased by a lower loop rate and still not gone.
- [Seeed wiki, SO-10xArm on LeRobot](https://wiki.seeedstudio.com/lerobot_so100m/): no status packet means the arm on that port is unpowered or a bus cable is loose; a dark LED means the cable from the previous servo is out.
- [Seeed, SO-ARM101 troubleshooting (2026-11-17)](https://www.seeedstudio.com/blog/2026/11/17/so-arm101-lerobot-troubleshooting-guide/): same symptom, plus check the short cable between joints 4 and 5, don't swap the leader and follower power supplies, re-run `lerobot-find-port` so the leader port is not written into the follower config, then isolate servos one at a time. IDs 1–6 must be unique and on the tutorial baud rate.

## What LeRobot already provides

A doctor that reimplements these would be a worse copy. The CLI points at them.

| Already in LeRobot 0.7 | What it is | What it does not do |
| --- | --- | --- |
| `lerobot-info` | Python, platform, Hub, datasets, numpy, ffmpeg, torch, CUDA, GPU, torchcodec, installed console scripts. It is written to run even when imports are half-broken. | No pass/fail thresholds, no calibration or dataset integrity. |
| `lerobot-find-port` | Interactive: list `tty*`, ask you to unplug, print the port that vanished. | No permission / `dialout` / udev check. On Linux it globs every `tty*`, not only USB serial. |
| `lerobot-setup-motors` | One motor alone on the bus; sets id and default baud (1_000_000). | Interactive, writes to the servo. A diagnostic must not do that by default. |
| `lerobot-calibrate` | Torque off, half-turn homing, record ranges, `wrist_roll` gets 0..4095, save JSON, write limits back to the servos. | No static "are these two files compatible" check. The prompt still does not spell out how picky the wrist pose is. |
| `lerobot-find-cameras` | Opens OpenCV and RealSense devices and writes a few frames. | No multi-camera USB budget, no "actual fps vs the yaml". The camera class itself raises if fps does not stick. |
| `lerobot-find-joint-limits` | Moves a connected arm and records limits. | Needs the arm and torque. Out of scope for a read-only doctor. |
| Dataset v3 reader | Refuses v2.1 with a pointer at `convert_dataset_v21_to_v30`. | Does not scan a local tree for timestamp holes, duplicate stamps, or a missing mp4 before training starts. |
| `num_read_retries = 2` | Absorbs a single bad status packet on the SO follower and the SO leader. | Hides a bus that is almost dead. A failure *rate* is the missing number. |

Motor map both classes use: `shoulder_pan=1`, `shoulder_lift=2`, `elbow_flex=3`, `wrist_flex=4`, `wrist_roll=5`, `gripper=6`, model string `sts3215`. Body joints normalize to degrees when `use_degrees` is true (the default, kept for old policies). The gripper normalizes to 0..100. Gripper connect-time writes (`Max_Torque_Limit` 500, and the current/overload limits) are a burnout guard, not something a file check can see.

## Checks that are software-only

These can be right without an arm. The MVP implements them, and the tests exercise them with fixtures.

1. **Interpreter and packages.** Python >= 3.12 for LeRobot 0.7, the installed LeRobot version, torch >= 2.7, whether that torch sees CUDA, ffmpeg on `PATH`, OpenCV import. This overlaps `lerobot-info` on purpose: the doctor has to run when LeRobot is missing or ancient, and it has to attach a verdict.
2. **Calibration JSON.** Presence, canonical path vs the old `so101_follower` / `so101_leader` folders, filename vs robot id, the six joint names, motor id vs the map above (LeRobot's `is_calibrated` does **not** compare ids), homing offset inside ±2047, range inside 0..4095 and non-empty, `wrist_roll` stored as a full turn (0..4095) on both arms, `drive_mode` agreement. `drive_mode` on Feetech is applied in software and is not written to the servo, so a mismatch survives a motor read.
3. **Local dataset layout.** `meta/info.json` `codebase_version`, v2.1 rejected with the converter command, declared video files, and — when `pyarrow` is installed — parquet row count against `total_frames`, per-episode timestamp gaps and duplicates, and ffprobe fps against `info.json` fps. v3 timestamps are episode-relative; duplicates across episodes are normal.
4. **Training headroom.** `nvidia-smi` or torch VRAM, and free disk on a chosen path. Thresholds used here (warn under 8 GiB, fail under 4 GiB, warn under 20 GiB disk, fail under 5 GiB) are planning numbers for two-camera image policies, not measurements from a training run.
5. **Serial-port listing and permissions.** `pyserial` or `/dev/ttyACM*` plus `/dev/serial/by-id`, write bit, `dialout` membership. This is a property of the computer. It does not prove the device is a Feetech board.

The leader/follower **homing gap** is only partly in this list. See the pitfalls. The MVP warns when `wrist_roll` offsets differ by more than 256 ticks and it says, in the finding, that this is a file heuristic. It does not fail the run on that number alone.

## Checks that need real hardware

These are in the CLI so the shape of the report is stable, behind `--probe-servos` / `--probe-cameras` or the mock bus. Shipping them unlabelled would be a false claim.

1. **Who is on the bus.** IDs present, duplicate replies, which baud actually answers. The MVP's probe is a read-only STS ping and sync-read of `Present_Position` (address 56, length 2, the public STS/SMS map). rustypot is what LeRobot trusts; this codec has not been run on an STS3215. Until it has, a disagreement with `lerobot-setup-motors` means the probe is wrong.
2. **Sync-read failure rate.** N samples, fraction with a missing id, a bad checksum, or an empty read. That is the #1252 / #3131 / Seeed symptom. The *cause* (dark LED, joint 4–5 cable, swapped PSU, unpowered hub, baud mix) is physical. The fix hint quotes those steps and does not tell anyone to edit site-packages first. Raising `num_read_retries` is the last line, and 0.7 already defaults it to 2.
3. **Physical wrist zero.** Issue #3193 problem 2, still reported after the crash fix. Both grippers have to be in the matching pose when ENTER is pressed, because that pose becomes normalized zero for a full-turn `wrist_roll`. A Seeed user still had ~180° of error until the servo's middle was recentered in RoboController. Files cannot see the horn or the hard stop.
4. **Camera fps and USB budget.** OpenCV's reported fps, and a hub guess from sysfs. The budget (USB 2 practical 30 MB/s, YUYV = width×height×2×fps, MJPG ≈ 0.15 byte per pixel as a stand-in) is an order-of-magnitude hint. Issue #1252's useful observation is simpler: several cameras and both arms on one cheap hub drop servo packets. The check warns at three cameras on one hub id even when the byte estimate looks fine.
5. **Anything with torque, motion, or power.** Cable isolation, LED checks, gripper burnout limits, PID values written at `configure()`. A doctor that writes those is a calibration tool. This one stays read-only.

Port identity ("this tty is the leader") needs the unplug test `lerobot-find-port` already does. Doing it non-interactively is not possible from software.

## Version and calibration-format pitfalls

These are the traps worth coding against. They are why a 0.4 tutorial and a 0.7 checkout produce "it calibrated but teleop is twisted."

**Python and the package split.** 0.7.1 requires Python ≥ 3.12 and torch ≥ 2.7, < 2.16. OpenCV is `opencv-python-headless>=4.10,<4.15`. People on the 0.4 SO-101 threads are often on Python 3.10. The doctor itself runs on 3.10 so it can tell them to make a 3.12 env.

**`lerobot.common` is gone.** Before 0.4 the imports were `lerobot.common.robots...`. A 0.3 install is not a configuration problem; it is the wrong tree. Verdict in the CLI: fail, with an upgrade hint.

**0.5.1 wrist crash vs current clamp.** Issue #3193: `set_half_turn_homings()` ran on every joint, including `wrist_roll`, and a Feetech homing offset is sign-magnitude with sign bit 11, so the legal range is **[-2047, 2047]**. A wrist sitting far from 2048 asked for a magnitude of 2048 or more and raised. On current `main`, `_get_half_turn_homings` clamps to that magnitude instead of raising, and the comment in-tree says the joint is then one tick off a true half turn. So:

- an offset with magnitude **> 2047** in a file cannot be written to an STS3215 (fail);
- an offset sitting **on** ±2047 is the clamp rail (warn);
- upgrading past 0.5.1 removes the crash and does not make the two wrists agree.

**Directory rename, same CLI name.** `RobotConfig` / `TeleoperatorConfig` still register `so101_follower`, `so100_follower`, `so101_leader`, `so100_leader`. The folder is `self.name`, which is now `so_follower` and `so_leader`:

- `~/.cache/huggingface/lerobot/calibration/robots/so_follower/<id>.json`
- `~/.cache/huggingface/lerobot/calibration/teleoperators/so_leader/<id>.json`

Override with `HF_LEROBOT_CALIBRATION`. `HF_LEROBOT_HOME` moves the parent. If `LEROBOT_HOME` is set, current LeRobot raises and tells you to use `HF_LEROBOT_HOME`. Files left in `robots/so101_follower/` or `teleoperators/so101_leader/` are invisible to 0.7. The doctor fails those and prints the destination. It does not move the file.

**On-disk record.** `MotorCalibration` is `id`, `drive_mode`, `homing_offset`, `range_min`, `range_max`, dumped with draccus as a JSON object per joint. A positional list is treated as a legacy entry and failed, because guessing the field order would mis-read a range as an offset. Unknown extra keys are ignored so a future draccus wrapper still loads.

**`wrist_roll` range.** Both `SOFollower.calibrate` and `SOLeader.calibrate` call `record_calibration("position", full_turn_motors=["wrist_roll"])`. The recorded mins/maxes are replaced with `0` and `resolution - 1` (4095). Older procedures, and the workaround of removing `wrist_roll` from that list, store a partial range. One arm full-turn and the other partial is a real file incompatibility (issue #3193, and the August 2026 comment that removing it from the list made the zeros worse). The doctor fails that pair.

**Ids are not part of `is_calibrated`.** The bus compares range and homing offset by joint name. A file that says the gripper is id 9 still "matches" the motors. The doctor fails id mismatches because teleop and setup scripts will not.

**Homing integers are not a shared coordinate system.** From `set_half_turn_homings`: offset = sign × ((4095 // 2) − raw position), and the Feetech sign subtracts, so the stored offset is `raw_at_pose − 2047` (then clamped). Equal offsets mean the two encoders read the same raw value at the calibration pose. That is what you want only if both horns were assembled the same way and both arms were posed together. The August 2026 thread is the counterexample: the physical middle was not raw 2048, and no LeRobot error fired. So the CLI **warns** above a 256-tick gap and tells you to pose both grippers and, if a Seeed tool shows the middle is elsewhere, recenter before calibrating. It does not call the gap a measured mechanical fault.

**Dataset v2.1 vs v3.0.** `CODEBASE_VERSION` in `dataset_metadata.py` is `v3.0`. v2.1 raises `BackwardCompatibilityError` and points at `lerobot.scripts.convert_dataset_v21_to_v30`. Layout difference that bites a naive file counter:

- v2.1: `meta/episodes.jsonl`, `meta/tasks.jsonl`, `data/chunk-000/episode_000000.parquet`, `videos/chunk-000/<key>/episode_000000.mp4`, one file per episode.
- v3.0: `meta/tasks.parquet`, `meta/episodes/chunk-*/file-*.parquet`, many episodes concatenated into `data/chunk-*/file-*.parquet`, video at `videos/<key>/chunk-*/file-*.mp4`.

Counting files and calling that `total_frames` is wrong for v3.0. The doctor counts parquet rows when pyarrow imports, and otherwise says the row check was skipped. `total_frames` in `info.json` can also be stale if a recorder crashed before the counter flush; a mismatch is a fail.

**Baud.** `SerialMotorsBus` opens at 1_000_000 every connect. A chain that answers only at 115200 will produce the same empty status packet as a dead cable. The probe tries 1_000_000, then 500_000, then 115_200, read-only, and fails if the answering rate is not 1_000_000. Changing the rate is `lerobot-setup-motors`'s job.

**`use_degrees`.** Default true. Old datasets and policies were trained in degrees. Flipping it without matching the dataset makes actions look like a calibration bug. The doctor does not read the training yaml in this MVP; it is called out here so the next iteration can.

## What the MVP deliberately skips

- Writing calibration, torque, baud, or IDs.
- RealSense-specific paths (`lerobot-find-cameras realsense` already covers discovery).
- Replay of a policy, or any "does the arm track" metric. That is a hardware project.
- Vendoring rustypot or LeRobot. Optional extras are `pyserial` and `pyarrow` only.
- Claiming that a green mock run means a bench is healthy. The report banner says the opposite.

## Recommendation: a paid tier that is honest

The free CLI is the right free product. It catches environment drift, the 0.5→0.7 calibration move, a v2.1 dataset, a tiny disk, and a port the user cannot open. Those are real, they are common, and they are cheap to automate. They are not why people lose a weekend.

The expensive failures are physical, and the public write-ups already name them:

- no status packet: power, the cable into a dark servo, especially joints 4–5, leader/follower supplies swapped, then one-servo isolation (Seeed);
- the same error in a loop: cameras and both arms on one unpowered hub (#1252, #3131);
- wrist teleop that jumps or hits the hard stop: the two arms were not posed together, or the servo middle is not 2048 (#3193 after the crash fix).

A paid "pro binary" that wraps this CLI would be selling the free part twice. A support offer can be priced because a person can see the LED and the gripper, which the program cannot. Suggested shape for PlayYan Robotics Lab, as a side project, with no SLA implied:

1. **Free.** This Apache-2.0 CLI, mock mode, and the report format. Issues and patches welcome. No promise of hardware truth until an arm exists.
2. **Report reading, on the order of $75.** The customer runs `so101-doctor check` (and attaches the calibration JSON plus a photo of the servo LEDs and both grippers in the calibration pose). You reply with an ordered list. You still have not touched their arm, and the reply should say that. This is worth money only because you refuse to hand-wave the wrist-zero case into a fake "fault" from the integers.
3. **Remote bench session, on the order of $180 for 45 minutes.** They share a camera aimed at the arm and a terminal. You walk Seeed's isolation order and a paired recalibration with both grippers posed the same way, then they re-run the doctor and you read the new JSON. This is the thing the CLI cannot become.
4. **Later, only after an arm is in the lab: a soak report.** Ten minutes of sync-read plus the cameras at the record resolution, on their machine, with the probe's register map confirmed against LeRobot's rustypot reads. Sell that as a bench report. Do not sell it now. Until that confirmation, the probe stays marked unvalidated, including in the paid reply.

Do not sell a closed fork of LeRobot, do not write servos from the paid tool, and do not put an employer name on it. The free tier stays Apache-2.0 so it can sit next to LeRobot without a license fight.

## What to build

Build the file, environment, dataset, and permission checks; they are feasible and they are tested here without hardware. Build the bus and camera checks as mocked, read-only adapters with an explicit unvalidated probe, so the report format is ready the day an arm shows up. Do not treat leader/follower homing integers as a measurement. Keep interactive setup inside LeRobot. Charge for time with the arm in frame, not for a second copy of this script.
