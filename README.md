# AMAN (أمان): Smart Child Localization and Recovery System Using BLE

AMAN is an academic IoT prototype that helps security staff find a child who has a small BLE transmitter. Two ESP32 receiver stations scan for the transmitter and print what they see over USB serial. A local Python server reads both stations at once, filters the RSSI values, estimates where the child is along the line between the stations, and shows the result live on a 2D map in the browser. The laptop's own Bluetooth can join as an optional third receiver (Station C), which turns the estimate into a rough 2-D position by trilateration.

> **Prototype notice.** The floor plan is a conceptual layout inspired by Al-Masjid An-Nabawi. It is not an architectural plan. Positions are RSSI-based estimates: along the line between two receivers, or a rough 2-D position (typically 1–2 m off indoors) when the third receiver is on. All child records are fictional demo data.

| Item | Details |
| --- | --- |
| Course | CS487 Internet of Things, University of Prince Mugrin |
| Hardware | 3 × ESP32 DevKit V1 (1 transmitter, 2 receivers), USB cables, power bank. Optional: the laptop's built-in Bluetooth as a third receiver |
| Software | Python 3.11+ (FastAPI, PySerial, SQLAlchemy/SQLite, WebSockets) and React + TypeScript + Vite + Tailwind |
| Runs | Fully offline on one Windows laptop at `http://127.0.0.1:8000`. No cloud, no accounts, no paid APIs, no telemetry |

![System overview](docs/images/overview.png)

## Quick start (Windows)

1. Install **Python 3.11+** (tick *Add python.exe to PATH*) and **Node.js 18+ LTS**.
2. Double-click **`setup.bat`**. It installs dependencies, builds the dashboard and creates the database. It is only needed once.
3. Close the **Arduino IDE Serial Monitor**, because only one program can use a COM port at a time.
4. Double-click **`start.bat`**. The dashboard opens in your browser.
5. Go to **Stations → Serial ports**, tick the two receiver COM ports and press **Connect selected**. AMAN restarts each board once to read its boot banner (`AMAN - Station A Starting`) and identifies Station A and Station B automatically.
6. Power the child transmitter from the power bank. Live RSSI appears within a few seconds.
7. Optional, for 2-D: on the same page, switch on **Laptop Bluetooth (Station C)**. Place the laptop off the A–B line, then drag Station C to the same spot on the map in **Edit stations**.

To try AMAN without the hardware, switch the header toggle to **Simulation**. A persistent blue banner shows that the data is synthetic. Simulated data is stored separately from real data and never mixed with it.

## Features

- **Hardware mode (default).** Reads both receiver COM ports concurrently and never generates data.
  - You choose the ports manually. Port names are never hard-coded.
  - Each station is identified from its own serial output.
  - The parser tolerates partial and malformed messages.
  - Lost ports are retried automatically.
  - A port cannot be assigned to a station that is already taken.
  - Error messages explain what to do, e.g. "port in use, close Serial Monitor" or "device unplugged".
- **Interactive map.** Shows:
  - Stations with coverage rings and animated signal waves.
  - RSSI-weighted signal lines.
  - The child marker with an uncertainty band, a trail and the last known position.

  Map controls: zoom, pan and fullscreen, layer toggles, and an edit mode where you drag stations and set the real A–B distance.
- **Localization.**
  - Signal processing per station: spike rejection by median absolute deviation, a 5-sample median and EMA smoothing (α = 0.2), all adjustable.
  - Stability: the nearest station only changes when another is 8 dB stronger for 3 cycles (or the current one loses its signal). The marker is smoothed, speed-limited (2 m/s), has a 0.25 m deadband and calms down when the transmitter is stationary. Smoothing delay is added to the uncertainty.
  - Distance: log-distance path-loss model, d = 10^((A − RSSI)/(10n)).
  - Position: relative position rel = dA/(dA + dB) along A–B.
  - Zones: follow the nearest-station decision (near X, or between stations when uncertain).
  - 2-D (optional): with a third receiver off the A–B line, weighted least-squares trilateration with an uncertainty circle. The estimate falls back to the A–B line when the third receiver is stale. See [docs/LOCALIZATION.md](docs/LOCALIZATION.md#3b-2-d-position-with-a-third-receiver-station-c).
- **Honest status handling.**
  - Status: searching, partial (one receiver offline), stale, signal lost, or system fault (no receivers).
  - The last known position is kept.
  - Quality is shown as Good, Moderate, Low or Unavailable, with the reasons. No invented percentages.
- **Missing-child workflow.**
  - Register a fictional child and their BLE tag, then open a report.
  - When the tag is detected, a prominent alert appears: it highlights the station, focuses the map and plays a sound (which you can mute). Repeat alerts are suppressed.
  - Recovery is confirmed only by an operator.
- **Calibration wizard.** Takes at least 20 samples at 1 m (or another known distance) and uses their median. It shows the spread and warns if it is too large.
- **Diagnostics.** A live localization pipeline view (raw, median and filtered RSSI, distance, age, rate, rejected spikes, the selected station and the reason for every switch, marker motion state), raw and parsed serial logs per port, counters, reconnect and restart-board buttons, and hints for common problems.
- **Evaluation mode.**
  - Accuracy runs: record ground-truth distances against estimates and get MAE, RMSE, bias, zone accuracy and RSSI standard deviation.
  - Latency trials: detection, signal loss and reconnection.
  - Everything exports to CSV.
- **Camera page with simple face recognition (MVP).**
  - Choose **Camera A, B or C**. They are three demonstration positions on the map, and all three use the laptop webcam.
  - Faces are recognized in the browser with `face-api.js`, against the children whose face was registered (Registered Children → *Scan face*, after guardian consent).
  - A match logs "*child* was seen on Camera A" in the activity feed and lights up that camera on the map.
  - Only a 128-number face descriptor is stored, never a photo. There is no recording and no upload.
- **Interface.** English and Arabic (RTL), light and dark themes. All timestamps are shown in Asia/Riyadh time.

## Repository layout

```
backend/            FastAPI server, serial and simulation data sources, tracking engine, SQLite
  app/services/     serial_parser, serial_manager, simulation, localization, tracking_engine, ...
  tests/            pytest suite (+ a real captured serial log fixture)
frontend/           React + TypeScript dashboard (built into frontend/dist)
firmware/           Original ESP32 sketches (unchanged), optional v2 in firmware/v2, fast-sampling v3 (A, B, C) in firmware/v3
docs/               Technical documentation (see below)
setup.bat           One-time setup
start.bat           Start AMAN and open the browser
dev.bat             Developer mode (hot reload) / `dev.bat test`
```

## Documentation

| Document | Contents |
| --- | --- |
| [docs/INSTALL.md](docs/INSTALL.md) | Installation, running, configuration, troubleshooting |
| [docs/HARDWARE_AND_FIRMWARE.md](docs/HARDWARE_AND_FIRMWARE.md) | Hardware setup, serial protocol, firmware review, optional v2 firmware |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture, deployment, data flow and BLE sequence diagrams, design decisions |
| [docs/LOCALIZATION.md](docs/LOCALIZATION.md) | Signal processing, path-loss model, relative position, zones, missing data, quality, calibration |
| [docs/DATABASE.md](docs/DATABASE.md) | Entity-relationship diagram and table reference, retention |
| [docs/API.md](docs/API.md) | REST and WebSocket reference |
| [docs/TESTING_AND_EVALUATION.md](docs/TESTING_AND_EVALUATION.md) | Automated tests, what has been verified on hardware, experiment procedure |
| [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) | Step-by-step demonstration script and report workflow |
| [docs/LIMITATIONS_AND_FUTURE_WORK.md](docs/LIMITATIONS_AND_FUTURE_WORK.md) | Known limitations and future work |

## Privacy and safety

- **Local only.** The server binds to `127.0.0.1` by default, so it is not reachable from the network.
- **Fictional demo data.** Children are stored by display name and code only. No national IDs or photos.
- **Face data is opt-in and local.** A face is registered only after the guardian's consent box is ticked. Only a numeric descriptor is stored (no photo), and it can be deleted at any time. Video is never recorded or uploaded; matching runs in the browser on this laptop.
- **Data you control.** Detection history is kept for a configurable retention period (30 days by default). Clearing it requires typing `CLEAR`.

## Verification status

The automated tests (118 backend tests and the frontend type-check) cover the parser, serial manager, localization (1-D and 2-D), the laptop Bluetooth receiver, the tracking engine, the stability filters (with synthetic RSSI), the face-data API and the API in software. On real hardware, **both stations ran at the same time** and each was identified from its boot banner (COM5 = Station B, COM6 = Station A). The **laptop Bluetooth receiver** was verified on its own: it saw the real beacon in every scan window. A 2-D run with all three receivers together, localization accuracy and latency have **not** been measured yet. The procedure is in [docs/TESTING_AND_EVALUATION.md](docs/TESTING_AND_EVALUATION.md), and no experimental results are claimed here.
