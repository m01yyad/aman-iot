# API reference

The base URL is `http://127.0.0.1:8000`. All endpoints return JSON. Errors use the standard FastAPI shape `{"detail": "..."}`, with a readable message. Interactive documentation is served at **`/docs`** (Swagger UI) while the server runs.

## System and tracking

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | Liveness: version, mode, server time |
| GET | `/api/system/status` | Mode, receivers, ports and counts |
| POST | `/api/system/mode` | `{"mode": "hardware" \| "simulation"}`. Stops the current data source, resets the engine and starts the other source |
| GET | `/api/tracking/state` | The full state snapshot (same as the WebSocket `state` message) |
| GET | `/api/tracking/rssi-history?seconds=120` | Raw and smoothed RSSI per station for the chart |
| GET | `/api/activity` | Recent activity events (current mode) |

## Serial ports and diagnostics

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/ports` | Available COM ports, including chip type, selection, worker state and identified station |
| POST | `/api/ports/select` | `{"ports": [{"port": "COM6", "expected_station": "Station_A" \| null}, …]}`. Opens **only** these ports and persists the choice. Rejects duplicate ports or duplicate expected stations (422) |
| POST | `/api/ports/{port}/reconnect` | Closes and reopens the port |
| POST | `/api/ports/{port}/reset` | Pulses RTS to restart the board, then re-identifies it |
| GET | `/api/diagnostics` | Per-port raw/parsed logs, counters, scan rate, hints, plus the troubleshooting list |
| POST | `/api/diagnostics/clear` | Clears logs and counters |

## Stations, map and calibration

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/stations` | Station configuration |
| PUT | `/api/stations/{id}` | Display name, map position, `rssi_at_1m`, `path_loss_exponent`, `coverage_radius_m` |
| GET / PUT | `/api/map` | Physical A–B distance and layout name |
| GET | `/api/calibration` | Current wizard session (progress, statistics, warnings) |
| POST | `/api/calibration/start` | `{"station_id", "distance_m" (default 1.0), "target_samples" (10–100, default 15)}`. At 1 m it calibrates A; at any other distance it calibrates n |
| POST | `/api/calibration/cancel` · `/discard` · `/apply` | Control the session. `apply` stores the record and updates the station |
| POST | `/api/calibration/{id}/manual` | Set A and n manually |
| POST | `/api/calibration/{id}/reset` | Back to the uncalibrated defaults (−59 dBm, 2.5) |
| GET | `/api/calibration/records` | Calibration history |

## Registry and reports

| Method | Path | Description |
| --- | --- | --- |
| GET / POST | `/api/children` | List or create a child (fictional profile: code, display name, age 0–17, clothing, notes, BLE device) |
| PUT / DELETE | `/api/children/{id}` | Update or delete |
| GET / POST | `/api/devices` | BLE tags (name, MAC, service UUID) |
| PUT / DELETE | `/api/devices/{id}` | Update or delete |
| GET | `/api/reports?status=active` | Missing reports (current mode) |
| POST | `/api/reports` | `{"child_id", "note", "last_seen_location"}`. Requires a linked BLE device. Only one active report per child |
| GET | `/api/reports/{id}` | Report with its alerts and related detections |
| POST | `/api/reports/{id}/recover` | **Operator** confirms recovery (`{"note"}`) |
| POST | `/api/reports/{id}/close` | Close without recovery |
| POST | `/api/reports/alerts/{id}/ack` | Acknowledge an alert |

## Face recognition (camera MVP)

Recognition runs in the browser. The backend stores only a 128-number descriptor per child and logs sightings.

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/faces` | Registered descriptors with child id, code and display name (used for matching in the browser) |
| PUT | `/api/children/{id}/face` | `{"descriptor": [128 numbers], "samples", "consent": true}`. Rejected with 400 without consent |
| DELETE | `/api/children/{id}/face` | Delete the face data. Deleting the child also deletes it |
| POST | `/api/camera/sightings` | `{"child_id", "camera": "A"\|"B"\|"C", "distance"}`. Logs a `camera_sighting` activity event ("X seen on Camera A") |

## History and settings

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/history/events` · `/measurements` · `/alerts` | Filters: `mode` (default `hardware`), `limit`; events also `event_type`, `since`, `until`, `offset`; measurements also `station_id`, `since` |
| GET | `/api/history/stats` | Counts per mode |
| GET | `/api/history/export/events.csv` · `/measurements.csv` | CSV export (`mode` query) |
| POST | `/api/history/clear` | `{"mode": "hardware" \| "simulation" \| "all", "confirm": "CLEAR"}` |
| GET | `/api/settings` | Current settings and defaults |
| PUT | `/api/settings` | Partial update, validated (422 with the reason). Mode and ports are changed through their own endpoints |
| POST | `/api/settings/reset` | Restore defaults, keeping mode and ports |

Settings for the third receiver: `laptop_scanner_enabled` (start or stop the laptop Bluetooth receiver, Station C; hardware mode only), `laptop_scan_window_s` (1–10 s, default 2.5), `child_ble_name` (default `AMAN_CHILD_001`) and `enable_2d` (default true). The `state` message carries `receivers.laptop_scanner`. Its tracking snapshot also carries `localization` (`"2d"`, `"line"` or null), `zone_stations`, `can_locate_2d`, a per-station `in_use`, and, in 2-D, `estimate.method = "2d"` with `x`, `y`, `sigma_xy_m` and `stations_used`.

## Simulation (409 unless in simulation mode)

| Method | Path | Body |
| --- | --- | --- |
| GET | `/api/simulation` | Current virtual transmitter and stations |
| POST | `/api/simulation/position` | `{"x", "y"}` in map units |
| POST | `/api/simulation/preset` | `{"preset": "near_a" \| "near_b" \| "middle" \| "quarter_a" \| "quarter_b"}` |
| POST | `/api/simulation/transmitter` | `{"enabled": bool}` (transmitter on/off, simulates signal loss) |
| POST | `/api/simulation/station` | `{"station_id", "connected": bool}` (simulates a receiver disconnecting) |
| POST | `/api/simulation/autowalk` | `{"enabled": bool}` |
| POST | `/api/simulation/noise` | `{"noise_db": 0–15}` |

## Evaluation

| Method | Path | Description |
| --- | --- | --- |
| GET / POST | `/api/evaluation/runs` | List or create runs (`name`, `physical_distance_m`, `near_zone_fraction`, `notes`) |
| GET / DELETE | `/api/evaluation/runs/{id}` | Detail with metrics per position, or delete |
| POST | `/api/evaluation/runs/{id}/collect` | `{"true_distance_m", "samples"}`. Records the next N detections |
| POST | `/api/evaluation/collect/cancel` | Stop collecting |
| GET | `/api/evaluation/runs/{id}/export.csv` | Samples CSV |
| GET | `/api/evaluation/latency` | Trials and the running trial |
| POST | `/api/evaluation/latency/start` | `{"trial_type": "detection" \| "signal_loss" \| "reconnection", "station_id"}` |
| POST | `/api/evaluation/latency/cancel` | Cancel the running trial |
| GET | `/api/evaluation/latency/export.csv` | Trials CSV |

## WebSocket `/ws`

On connect, the server sends a `state` message and an `activity_snapshot`. The client may send the text `ping`; the server answers `{"type":"pong"}`.

| `type` | Payload | When |
| --- | --- | --- |
| `state` | `mode`, `server_time`, `tracking` (status, zone, estimate, last known position, quality, stations, trail), `receivers`, `active_reports`, `calibration`, `evaluation`, `simulation` | On change (at most 4 per second) and every 1 s |
| `measurement` | `mode`, `measurement` (station, raw, smoothed, distance, timestamp) | Every accepted detection |
| `activity` | `event` | New activity log entry |
| `alert` | `alert` (report, child, station, zone, message, severity) | Missing-report alerts |
| `calibration` | `calibration` session status | While calibrating |
| `evaluation` | `collection` progress or `trial` result | During evaluation |
