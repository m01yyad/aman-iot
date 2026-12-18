# Database

AMAN uses a single SQLite file, `backend/data/aman.db` by default, accessed through SQLAlchemy 2. WAL journaling and foreign keys are enabled. All timestamps are stored as **UTC epoch seconds** (`FLOAT`) and displayed in **Asia/Riyadh (UTC+3)**.

On first start the database is created and seeded with:

- Station_A and Station_B at their default map positions
- A 4.0 m A–B distance
- BLE device `AMAN_CHILD_001` with its service UUID
- One fictional child, "Demo Child (fictional)" (`DEMO-001`)

## Entity-relationship diagram

```mermaid
erDiagram
  BLE_DEVICES ||--o{ CHILDREN : "worn by"
  CHILDREN ||--o{ MISSING_REPORTS : "subject of"
  MISSING_REPORTS ||--o{ ALERT_EVENTS : "raises"
  STATIONS ||--o{ CALIBRATION_RECORDS : "calibrated by"
  EVALUATION_RUNS ||--o{ EVALUATION_SAMPLES : "contains"

  STATIONS {
    string id PK "Station_A"
    string display_name
    float map_x
    float map_y
    float rssi_at_1m
    float path_loss_exponent
    bool calibrated
    float calibrated_at
    float coverage_radius_m
  }
  CALIBRATION_RECORDS {
    int id PK
    string station_id FK
    string mode
    string kind "rssi_at_1m | path_loss"
    float distance_m
    float median_rssi
    float std_db
    int sample_count
    json samples
    float result_rssi_at_1m
    float result_path_loss_exponent
    string quality
  }
  BLE_DEVICES {
    int id PK
    string device_name
    string mac_address
    string service_uuid
  }
  CHILDREN {
    int id PK
    string child_code
    string display_name
    int age
    string clothing
    int ble_device_id FK
  }
  MISSING_REPORTS {
    int id PK
    int child_id FK
    string mode
    string status "active | recovered | closed"
    string last_seen_location
    string last_known_zone
    float last_detected_at
    int detection_count
    float created_at
    float recovered_at
  }
  ALERT_EVENTS {
    int id PK
    float ts
    string mode
    int report_id FK
    string alert_type
    string severity
    string station_id
    string zone
    bool acknowledged
  }
  DETECTION_EVENTS {
    int id PK
    float ts
    string mode
    string event_type
    string severity
    string station_id
    string zone
    float rssi
    json details
  }
  RSSI_MEASUREMENTS {
    int id PK
    float ts
    string mode
    string station_id
    string device_mac
    int rssi_raw
    float rssi_smoothed
    float distance_m
    bool accepted
  }
  MAP_CONFIG {
    int id PK
    float physical_distance_m
    string layout_name
  }
  APP_SETTINGS {
    string key PK
    json value
  }
  EVALUATION_RUNS {
    int id PK
    string name
    string mode
    float physical_distance_m
    float near_zone_fraction
    json settings_snapshot
  }
  EVALUATION_SAMPLES {
    int id PK
    int run_id FK
    float true_distance_m
    string true_zone
    float est_distance_m
    string est_zone
    float rssi_a_raw
    float rssi_b_raw
  }
  LATENCY_TRIALS {
    int id PK
    string mode
    string trial_type
    string station_id
    float started_at
    float completed_at
    float latency_s
    string status
  }
```

## Tables

| Table | Purpose |
| --- | --- |
| `stations` | Receiver configuration: map position, path-loss parameters, calibration state, coverage radius |
| `calibration_records` | Every completed calibration session, including the raw samples |
| `ble_devices` | Registered BLE tags (name, MAC, service UUID) |
| `children` | Fictional child profiles linked to a tag. No photos or national IDs |
| `missing_reports` | Missing-child cases: active → recovered (by operator) or closed |
| `alert_events` | Alerts raised for reports: detected, re-detected, zone update, signal lost |
| `detection_events` | The activity log: connections, detections, signal loss and recovery, zone changes, faults, mode changes |
| `rssi_measurements` | Raw and smoothed RSSI per detection (optional, written in batches every 3 s) |
| `map_config` | Physical A–B distance and layout name |
| `app_settings` | Runtime settings as a JSON row (`runtime`) |
| `evaluation_runs`, `evaluation_samples` | Accuracy experiments: ground truth vs. estimate |
| `latency_trials` | Detection, signal-loss and reconnection latency measurements |

## Separating hardware and simulation data

Every live-data table carries a `mode` column (`hardware` or `simulation`). The backend never writes simulated observations while in hardware mode, or the reverse. The History, Reports and Evaluation pages filter by mode, and CSV exports include the column.

## Retention and deletion

- Retention defaults to **30 days** (Settings → Data retention). A maintenance task runs at startup and then every 6 hours. It deletes `rssi_measurements`, `detection_events` and `alert_events` older than the retention period, and calibration records older than one year beyond it.
- **Detection History → Clear history** deletes the measurements, events, alerts, missing reports, evaluation runs and latency trials of one mode, or of both. It requires typing `CLEAR` to confirm. Children, BLE devices, station configuration and calibration are kept.
- To start completely fresh, stop AMAN and delete `backend/data/aman.db`. It is recreated on the next start.
