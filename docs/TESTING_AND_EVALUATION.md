# Testing and evaluation

## 1. Automated tests

Run `dev.bat test`, or `cd backend && python -m pytest` followed by `cd frontend && npm run typecheck`.

**118 backend tests.** All of them run **without hardware.** Serial ports are replaced by an in-memory `FakeSerial`, and one test replays a **real capture** from the Station A board (`tests/fixtures/station_a_boot_capture.log`).

| File | Tests | Covers |
| --- | --- | --- |
| `test_serial_parser.py` | 32 | Station A and B blocks, "not detected", byte-by-byte feeding, incomplete lines, port opened mid-message, back-to-back blocks, missing closing separator, missing RSSI, RSSI range validation, invalid MAC, boot banner, reboot inside a block, garbled bytes, over-long lines, transmitter banner, v2 heartbeat and warning lines, the real hardware capture |
| `test_serial_manager.py` | 14 | Two ports read concurrently, identification from boot banner, duplicate station assignment prevented, selection validation, expected vs. identified station, port in use (readable error + retry), unplugging, silent port is not operational, ports released on stop, reset pulse, error classification, de-duplication within a scan |
| `test_localization.py` | 15 | EMA formula, noise smoothing, MAD spike rejection and sustained-change acceptance, median, path-loss distance, relative position direction, division-by-zero guard, projection, zone thresholds, repeated evidence, hysteresis, quality levels |
| `test_tracking_engine.py` | 12 | Estimate toward the stronger station, central estimate for similar signals, single station gives coverage only, missing reading ≠ zero, stale → lost with last known position kept, searching, disconnected station excluded, all receivers offline gives system fault (not "missing child"), no receivers, trail contains only real estimates, event transitions |
| `test_localization_2d.py` | 14 | Trilateration from exact distances, inconsistent circles stay bounded with a larger σ, collinear or too few receivers give no 2-D fix, 3-receiver 2-D estimate off the A–B line, *near Station C* zone, fallback to the line when C is stale, only C fresh gives C coverage, an offline C is not counted, 2-D can be disabled, laptop scanner child matching, one median detection per scan window, scanner thread and link state, Bluetooth-off error |
| `test_stability.py` | 12 | **Synthetic RSSI (seeded noise and fades, not real measurements):** switching needs an 8 dB margin for 3 consecutive cycles, a cycle needs every fresh station, an immediate switch when the current station loses its signal, the speed limit (no teleporting), the deadband, a stationary transmitter between A and B causes no station flapping and a calm marker, a stationary transmitter near A keeps A, walking A → B is followed without exceeding the speed limit, tracking resumes after a long stationary period, lost-station switch reason, diagnostics fields, one-time upgrade of old stored filter settings |
| `test_faces.py` | 4 | Face registration needs consent and a 128-number descriptor, list/replace/delete, sighting logs a `camera_sighting` activity event, deleting a child deletes its face data |
| `test_api_integration.py` | 15 | Seed data, hardware mode by default, **serial → parser → engine → API end-to-end**, missing port error, duplicate port selection rejected, WebSocket initial state and live updates, **simulation and hardware data never mix**, simulation controls, missing-report alert only once + manual-only recovery, calibration workflow, settings validation, map and station persistence, children CRUD constraints, clearing history requires confirmation, evaluation with simulated ground truth |

Simulated tests and hardware tests are kept apart. Everything above is a software test. The end-to-end API test uses `FakeSerial` to feed byte streams in the real firmware format; this is **not** a hardware test.

## 2. What has been verified on real hardware

| Check | Status | Notes |
| --- | --- | --- |
| COM port enumeration (CP210x on COM5 and COM6) | ✅ Verified | Both boards listed with the correct chip |
| Opening a port selected in the UI, reading Station A | ✅ Verified | Station A (COM6) identified from its boot banner after an RTS reset |
| Live detections from the real transmitter to the dashboard | ✅ Verified (Station A only) | RSSI about −30 to −33 dBm with the transmitter very close to Station A. Status correctly showed *partial / single-station coverage* |
| "Port in use" handling | ✅ Verified | COM5 was held by the Arduino IDE. AMAN showed the readable message and kept retrying |
| Stuck fast-scan loop and recovery by reset | ✅ Observed | About 2,000 `Scanning` lines in a few seconds, fixed by the RTS reset |
| Station B, and both stations at the same time | ✅ Verified | COM5 identified as Station_B and COM6 as Station_A from their boot banners, both receiving detections at the same time (about 21 each in the operator's session) |
| Laptop Bluetooth as Station C | ✅ Verified (alone) | Intel Wireless Bluetooth saw `AMAN_CHILD_001` (d4:e9:f4:b4:d8:96) at about −44 to −57 dBm. Every 2.5 s window had a reading (9 of 9). Status correctly showed *Station C coverage* |
| 2-D position with A, B and C running together | ⏳ **Not yet verified** | Checked in simulation only: about 0.5 m error at one test point. Needs a run with both boards and the laptop scanner together |
| Localization accuracy, zone accuracy, latency | ⏳ **Not measured** | Follow the procedure below |
| Unplugging and replugging a board | ⏳ Not verified on hardware | Covered by software tests using the real Windows error text |
| v2 firmware | ⏳ Compiled only | Not uploaded |
| v3 firmware (fast sampling) | ⏳ Compiled only | Station A, B and C sketches compile (82% flash, default partition). Not uploaded or tested on the boards |
| Stability filters (median, MAD, hysteresis, smoothing) | ⏳ Software only | Tested with synthetic RSSI and in simulation, not yet on real hardware |

## 3. Hardware evaluation procedure

Use **Real Hardware** mode. Results recorded in simulation mode are labelled `simulation` in the UI and in the CSV, and must not be reported as experimental results.

### 3.1 Setup

1. Place Station A and Station B at a measured distance **D**, for example 4.00 m, at the same height (about 1 m), with nothing in between. Note the room, the obstacles and how many people are present.
2. Enter D on the map with **Edit stations**.
3. Optionally, calibrate each station with the wizard (RSSI at 1 m, at least 10 samples). Record whether calibration was used.
4. Mark test positions on the floor along the A–B line. The Evaluation page suggests 0.125 D, 0.25 D, 0.5 D, 0.75 D and 0.875 D.

### 3.2 Accuracy runs (Evaluation page)

1. Create a run, with notes on the environment and calibration state.
2. Put the transmitter at the first mark, measuring from Station A. Enter the measured distance and press **Record samples** (for example 20 samples). Do not move the transmitter. One sample is recorded per new detection.
3. Repeat for every mark. Repeat the whole run with different transmitter orientations or with a person standing nearby, if you want to show the effect.
4. Read the results:
   - **MAE** and **RMSE** of the distance from A.
   - **Bias**: positive means the estimate is too far from A.
   - **Zone accuracy**: the ground-truth zone is near A if the true distance is < 0.33 D, near B if it is > 0.67 D, and between otherwise. The fraction can be changed.
   - **σ RSSI** per station, the estimate rate, and a table per position.
5. **Export CSV** for the report.

### 3.3 Latency trials

| Trial | Procedure | Measured until |
| --- | --- | --- |
| Detection | Transmitter OFF. Press **Power ON now** and switch it on at the same moment | First detection by any station |
| Signal loss | Transmitter detected. Press **Power OFF now** and switch it off | Status becomes *signal lost*. Expected to be at least the lost timeout (10 s) |
| Reconnection | Select a station and press **Plug in now** while plugging in its USB cable | That station is operational again |

Repeat each trial at least 5 times and report the mean, minimum and maximum, which you can get from the CSV. The latency includes the human reaction time when pressing the button.

### 3.4 What to report

- The real measured values only, with environment details, sample counts and whether calibration was used.
- The limitations: 1-D with two receivers, a rough 2-D estimate with three, RSSI variability. No accuracy figures are included in this repository, because none have been measured yet.

## 4. Manual acceptance checklist

- [ ] `setup.bat` completes on a clean machine. `start.bat` opens the dashboard.
- [ ] With no ports selected, status shows **No receivers connected**.
- [ ] Select both ports. Both stations are identified and show as online.
- [ ] With the transmitter off, status is **Searching**. With it on, status is **Tracking**, with a position on the map.
- [ ] Move the transmitter near A, then the middle, then near B. The zone changes with a delay of about 3 evaluations.
- [ ] Unplug Station B. Status shows **Partial** and B goes offline. Plug it back in and it reconnects automatically.
- [ ] Unplug both. Status shows **System fault**, not "child missing".
- [ ] Switch the transmitter off. Status goes **Stale**, then **Signal lost**, and the last known position is still shown.
- [ ] Open a missing report and power on the transmitter. One alert appears with sound, and the map focuses. The report stays active until an operator presses **Mark as recovered**.
- [ ] Simulation mode shows the blue banner. History in hardware mode contains no simulated rows.
- [ ] Arabic language switches the layout to RTL. The light theme works.
