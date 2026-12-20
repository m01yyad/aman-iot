# Demonstration guide

This is a script for a 10–15 minute live demonstration with the real hardware, plus a fallback that uses simulation mode.

## Before the demo (10 minutes)

1. Charge the power bank. Check that the transmitter runs `Aman_Child.ino` (its LED should be on).
2. Place Station A and Station B about 4 m apart on two tables, with the USB cables reaching the laptop.
3. **Close the Arduino IDE completely.** Run `start.bat`.
4. Go to **Stations → Serial ports**, tick both CP210x ports and press **Connect selected**. Wait until both rows show `Station_A` and `Station_B` in green.
5. Measure the real A–B distance. On **Live Tracking**, press **Edit stations** on the map, type the distance and press Save. Drag the station icons so they sit on the map where the boards are in the room.
6. Optionally, calibrate each station at 1 m (Stations → Calibration, about 30 s per station).
7. Check that **Detection History** is in Hardware mode and that **Missing Reports** has no active report. Open **Overview**.
8. Unmute the alert sound (speaker icon) and set the laptop volume.

## Demo script

| # | Action | What to point out |
| --- | --- | --- |
| 1 | Overview with the transmitter **off** | Both receivers online. Status **Searching**. "AMAN separates *no child detected* from *no receiver working*." |
| 2 | Open **Diagnostics** | The raw serial output of each board scrolls live. No Arduino Serial Monitor is needed. Counters, and identification from the boot banner |
| 3 | Back to Overview. Power the transmitter **on** near Station A | Within a few seconds the status turns **Tracking**, the child marker appears near A and the zone is **Near Station A**. The RSSI chart and signal lines react |
| 4 | Walk slowly to the middle, then to Station B | The marker moves along the A–B axis, and the zone changes after repeated evidence (no flicker). Point at the uncertainty band and the note "estimate along the A–B line only" |
| 5 | Show the child panel | Raw vs. EMA RSSI, estimated distances, quality label with reasons, "uncalibrated" note (if not calibrated) |
| 6 | **Registered Children** → Demo Child (fictional) → **Report missing** | Report created. The header shows 1 active report |
| 7 | Bring the transmitter near Station B | A **prominent alert** appears with sound: "Detected near Station B". The map focuses and the station is highlighted. It does not repeat for every packet |
| 8 | Open the report | Timeline of alerts and detections, last known zone, live status. Point out that recovery is **not automatic** |
| 9 | Switch the transmitter **off** | Status goes **Stale**, then **Signal lost** (about 10 s). The last known position stays on the map with its timestamp, and a signal-lost alert is added to the report |
| 10 | Unplug Station B's USB cable | B goes offline within a few seconds. Status shows **Partial** (coverage only) and Diagnostics explains the disconnection. Plug it back in and it reconnects automatically |
| 11 | Report → **Mark as recovered** | Only the operator closes the case. The activity log records it |
| 12 | Optional: **Camera** | Manual live preview assigned to a zone. Nothing is recorded, analyzed or uploaded |
| 13 | Optional: switch to **Arabic** and the **light** theme | Full RTL layout |
| 14 | Optional: **Evaluation** | Explain how accuracy and latency were (or will be) measured with ground truth |

## Missing-child report workflow

```mermaid
stateDiagram-v2
  [*] --> Active : Operator opens report<br/>(child has a BLE tag)
  Active --> Active : Tag detected → ALERT (once per episode)<br/>zone update / signal lost → timeline entry
  Active --> Recovered : Operator confirms recovery
  Active --> Closed : Operator closes (false alarm, etc.)
  Recovered --> [*]
  Closed --> [*]
  note right of Active
    Alerts never close a report.
    Re-detections within the cooldown
    (120 s) are logged quietly.
  end note
```

```mermaid
sequenceDiagram
  participant O as Operator
  participant UI as Dashboard
  participant S as Server
  participant R as Receivers
  O->>UI: Report missing (Demo Child)
  UI->>S: POST /api/reports
  S-->>UI: report active
  R->>S: detection (Station B, -58 dBm)
  S->>S: AlertManager: new detection episode
  S-->>UI: WS alert + state
  UI->>O: Prominent alert, sound, map focus
  O->>UI: Go to location, find child
  O->>UI: Mark as recovered
  UI->>S: POST /api/reports/{id}/recover
  S-->>UI: report recovered (logged)
```

## Fallback: simulation mode

If a board fails during the presentation, switch the header toggle to **Simulation**. The blue banner makes it clear the data is synthetic.

- **Simulation controls** (Overview): Move to A / Between / Move to B, auto patrol, transmitter on/off (signal loss), disconnect Station A or B (partial and fault states), and an RSSI noise slider.
- Drag the dashed **virtual transmitter** on the map. The true simulated position is drawn as a small cross next to the estimate, which shows the estimation error.

Simulated data is stored with `mode = simulation` and never appears in the hardware history.

## Questions you may be asked

- **"Why not exact 2D position?"** Two receivers give one ratio, so position is only known along A–B. Real 2D needs three or more anchors and fingerprinting. See [LIMITATIONS_AND_FUTURE_WORK.md](LIMITATIONS_AND_FUTURE_WORK.md).
- **"How accurate is it?"** Show your measured Evaluation results. If you have not run the evaluation, say so; do not quote numbers.
- **"What if a receiver dies?"** The system shows *partial* or *system fault* states instead of falsely reporting the child as missing.
- **"Privacy?"** Everything is local and the data is fictional. The camera is not recorded or uploaded. Face recognition is opt-in per child (guardian consent), runs in the browser, and stores only a numeric descriptor, never a photo.
