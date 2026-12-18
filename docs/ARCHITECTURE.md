# Architecture

## Overview

AMAN is a single local web application. One Python process owns the hardware: it reads the serial ports, runs the tracking engine, stores data in SQLite and serves both the REST/WebSocket API and the built React dashboard. The browser only displays state and sends operator commands.

```mermaid
flowchart LR
  subgraph Field["Physical environment"]
    C["Child transmitter<br/>ESP32 · BLE advertising<br/>AMAN_CHILD_001"]
    A["Station A<br/>ESP32 · BLE scanner"]
    B["Station B<br/>ESP32 · BLE scanner"]
    C -. "BLE adv (RSSI)" .-> A
    C -. "BLE adv (RSSI)" .-> B
  end

  subgraph Laptop["Windows laptop (127.0.0.1)"]
    subgraph Backend["Python backend (FastAPI)"]
      direction TB
      DS{{"StationDataSource"}}
      SER["SerialManager<br/>1 thread per port<br/>SerialLineParser"]
      SIM["SimulationDataSource<br/>(simulation mode only)"]
      MQ["MQTT source<br/>(future work)"]
      TS["TrackingService<br/>async consumer · ticker"]
      ENG["TrackingEngine<br/>filters · path-loss · zones · status"]
      AL["AlertManager"]
      CAL["CalibrationService"]
      EV["EvaluationService"]
      DB[("SQLite<br/>aman.db")]
      WS["WebSocket /ws"]
      REST["REST /api/*"]
      SER --> DS
      SIM --> DS
      MQ -.-> DS
      DS -->|Observation| TS
      TS --> ENG
      TS --> AL
      TS --> CAL
      TS --> EV
      TS --> DB
      AL --> DB
      TS --> WS
      REST --> TS
      REST --> DB
    end
    UI["React dashboard<br/>(browser)"]
    WS <--> UI
    REST <--> UI
  end

  A == "USB serial 115200" ==> SER
  B == "USB serial 115200" ==> SER
```

## Deployment

```mermaid
flowchart TB
  subgraph PC["Laptop · Windows 10/11"]
    direction TB
    BR["Edge / Chrome<br/>http://127.0.0.1:8000"]
    PY["python -m app (uvicorn)<br/>binds 127.0.0.1:8000"]
    DIST["frontend/dist<br/>(static build)"]
    DBF[("backend/data/aman.db")]
    COMA["COMx (CP210x)"]
    COMB["COMy (CP210x)"]
    BR <-- "HTTP + WebSocket" --> PY
    PY --- DIST
    PY --- DBF
    PY --- COMA
    PY --- COMB
  end
  STA["ESP32 Station A"] -- USB --> COMA
  STB["ESP32 Station B"] -- USB --> COMB
  CH["ESP32 child transmitter<br/>+ power bank"] -. BLE .-> STA
  CH -. BLE .-> STB
```

Nothing leaves the laptop: no cloud services, no external fonts or CDNs, no telemetry. The server binds to the loopback interface by default.

## BLE detection sequence

```mermaid
sequenceDiagram
  autonumber
  participant C as Child ESP32
  participant S as Station ESP32
  participant P as PortWorker (thread)
  participant T as TrackingService (asyncio)
  participant E as TrackingEngine
  participant U as Dashboard

  loop every ~2.5 s
    S->>P: "Scanning for child..."
    P->>T: Observation(scan_started) [station alive]
    C-->>S: BLE advertisement (name / UUID)
    S->>P: detection block (Station, Child ID, MAC, RSSI)
    P->>P: parse + validate + de-duplicate within scan
    P->>T: Observation(detection, rssi) via call_soon_threadsafe
    T->>E: ingest(observation)
    E->>E: outlier gate → median → EMA → distance → rel. position → zone
    T-->>U: WS "measurement" + throttled "state"
    alt nothing matched during the scan
      S->>P: "Child NOT detected in this scan"
      P->>T: Observation(not_detected)
    end
  end
  Note over T,E: A 1 s ticker re-evaluates freshness (stale / lost / partial / fault) even when no data arrives
```

## Data flow

```mermaid
flowchart LR
  R["Raw bytes"] --> L["Line assembly<br/>(partial reads)"]
  L --> PZ["Block state machine<br/>validation"]
  PZ -->|MALFORMED| DG["Diagnostics log<br/>+ counters"]
  PZ -->|DETECTION| ID["Station identity<br/>+ duplicate-port check"]
  ID --> OB["Observation<br/>(mode = hardware)"]
  OB --> F["Per-station filter<br/>outlier gate · median · EMA"]
  F --> D["Path-loss distance<br/>dA, dB"]
  D --> REL["rel = dA/(dA+dB)<br/>projection on A–B"]
  F --> Z["Zone classifier<br/>6 dB · hysteresis · confirmations"]
  REL --> SN["Snapshot<br/>status · quality · trail"]
  Z --> SN
  SN --> WS["WebSocket"]
  SN --> TR["Transition detection"]
  TR --> EVT[("detection_events")]
  TR --> AM["AlertManager"]
  AM --> ALT[("alert_events / reports")]
  F --> MW["MeasurementWriter (batched)"] --> MS[("rssi_measurements")]
```

## Backend modules

| Module | Responsibility |
| --- | --- |
| `services/observations.py` | `Observation`, `DataMode`, `LinkStatus` and the abstract **`StationDataSource`** interface |
| `services/serial_parser.py` | Pure, incremental parser for the firmware output, with no I/O, so it is unit-testable |
| `services/serial_manager.py` | Port enumeration, user selection, one `PortWorker` thread per port, reconnection, station identification, duplicate prevention, diagnostics. Implements `StationDataSource` |
| `services/simulation.py` | `SimulationDataSource`. Mimics the firmware's timing and RSSI behaviour, and is only active in simulation mode |
| `services/localization.py` | Pure maths: EMA, median and outlier filter, path-loss distance, relative position, uncertainty, zone classifier, quality rules |
| `services/tracking_engine.py` | Per-station state, freshness, status machine, estimate, trail, last known position |
| `services/tracking_service.py` | The asyncio orchestrator. Thread-safe intake, ticker, broadcasting, event log, mode switching |
| `services/alert_manager.py` | Missing-report alerts: one alert per detection episode, cooldown, signal-lost alerts |
| `services/calibration.py` | Calibration wizard sessions |
| `services/evaluation.py` | Accuracy runs, metrics, latency trials, CSV export |
| `services/persistence.py` | Batched measurement writes, retention, station config loading |
| `routers/*` | REST endpoints (see [API.md](API.md)) |

## Key design decisions

- **Data-source abstraction.** `TrackingService` only sees `Observation` objects from a `StationDataSource`. Serial and Simulation are the two implementations. An MQTT/Wi-Fi source would be a third, with no changes to the engine, UI or database.
- **Mode separation.** Every observation and every live-data row (`rssi_measurements`, `detection_events`, `alert_events`, `missing_reports`, evaluation and latency records) is tagged `hardware` or `simulation`. When the mode changes, the active source is stopped and the engine is reset, and any observation whose mode does not match the active mode is dropped and counted. The UI shows a persistent banner in simulation mode, and history pages filter by mode.
- **Threads for serial, asyncio for everything else.** PySerial is blocking, so each port has its own thread. Observations cross into the event loop with `loop.call_soon_threadsafe`, so engine state is only touched from one thread.
- **Liveness separate from detection.** A station is *operational* while it keeps printing anything at all: scan lines, "not detected" lines or detections. This is what lets the system tell "child not near the stations" apart from "receiver disconnected" (*system fault*).
- **Pure functions for the maths.** All of the localization maths is side-effect-free and unit-tested.
- **Recovery is never automatic.** An alert can focus the map, but only an operator can mark a report as recovered.

## Frontend

React 19 + TypeScript + Vite + Tailwind 4, with lucide icons, Recharts and bundled IBM Plex fonts.

- **State.** A single WebSocket (`useLive`) delivers the full state snapshot (throttled to 4 per second), along with measurement, activity, alert, calibration and evaluation messages. The socket reconnects with backoff and shows a "connection lost" overlay while it does.
- **Routing.** Hash-based (`#/live`, `#/stations` …). Pages are lazy-loaded.
- **Map.** Hand-written SVG (`components/map`). The floor plan is an original schematic drawing. Stations are draggable in edit mode, and the virtual transmitter is draggable in simulation mode.
- **i18n.** English is the default. Arabic switches `dir="rtl"`; the map keeps its geometry left-to-right.
- **Themes.** Dark (default) and light, through CSS variables using the brand palette.
