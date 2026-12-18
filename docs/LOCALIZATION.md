# Localization method

AMAN estimates **where along the line between Station A and Station B** the transmitter is, and which station it is closest to. With two receivers this is a one-dimensional estimate. It is **not** 2D trilateration: the position perpendicular to the A–B line cannot be determined, and the map draws it as a band rather than a point.

All functions described here live in `backend/app/services/localization.py` (pure maths) and `tracking_engine.py` (state). The default values can be changed on the Settings page.

## 1. Signal processing (per station)

Each detection's RSSI goes through three steps, in this order.

1. **Validation.** RSSI must be an integer in [−120, −1] dBm. Invalid values are rejected by the parser.
2. **Outlier gate** (default 15 dB, 0 = off). If a sample differs from the current smoothed value by more than the gate, it is held back once. If the next sample confirms the jump, both are accepted, so a real movement is not filtered out. A single isolated spike is discarded.
3. **Median filter** (window 1 = off; 3 or 5 removes spikes at the cost of extra latency).
4. **Exponential moving average.**

   smoothed_t = α · RSSI_t + (1 − α) · smoothed_(t−1),  with α = 0.35 by default

   A higher α reacts faster but is noisier. The first sample initialises the filter.

The signal stability is the standard deviation of the last 8 raw samples, with a floor of 2 dB. It is used for the uncertainty and the quality label.

## 2. Distance (log-distance path-loss model)

d = 10 ^ ((A − RSSI_smoothed) / (10 · n))

| Parameter | Default | Meaning |
| --- | --- | --- |
| A | −59 dBm | RSSI at 1 m (per station) |
| n | 2.5 | Path-loss exponent (2 = free space, 2.5–4 indoors) |

The result is clamped to 0.05–200 m. Both parameters are **uncalibrated defaults** until the calibration wizard is run for a station, and the UI says so. Indoor RSSI is affected by bodies, multipath, antenna orientation and the ESP32's own variation, so distances are rough even after calibration.

**Uncertainty.** First-order error propagation: σ_d = d · ln(10) / (10 n) · σ_RSSI.

## 3. Relative position along A–B

rel = dA / (dA + dB),  where rel = 0 is at Station A and rel = 1 is at Station B.

- Inputs are guarded against zero, infinity and NaN, and the result is clamped to [0, 1].
- The map position is the projection onto the segment: P = A + rel · (B − A). The distance from A in metres is rel · D, where D is the physical A–B distance you enter in edit mode (default 4 m).
- Uncertainty: σ_rel = √((dB · σ_A)² + (dA · σ_B)²) / (dA + dB)². It is drawn as the length of the uncertainty ellipse along the A–B line. The width across the line is a fixed illustrative band, since it cannot be measured.

Using the ratio rather than the absolute distances cancels part of the common error. For example, if both stations are affected equally by the body blocking the signal, the ratio barely changes. It does not cancel errors that differ between the stations.

## 4. Zones

The zone is decided by the difference in smoothed RSSI, Δ = RSSI_A − RSSI_B (in dB), not by the distances:

| Condition | Zone |
| --- | --- |
| Δ ≥ +6 dB | Near Station A |
| Δ ≤ −6 dB | Near Station B |
| otherwise | Between stations (overlap) |
| only A detects (fresh) | Station A coverage (no position) |
| only B detects (fresh) | Station B coverage (no position) |

Two mechanisms stop the zone from flickering:

- **Hysteresis (2 dB).** Once the zone is "Near A", it only leaves when Δ falls below 6 − 2 = 4 dB.
- **Repeated evidence (3).** A new comparative zone is adopted only after 3 consecutive evaluations agree. A transition out of unknown or single-station coverage is adopted immediately.

## 5. Freshness, missing data and status

| Term | Rule (default) |
| --- | --- |
| *Operational* station | Serial data, of any kind, received within the last 8 s |
| *Fresh* reading | Last detection ≤ 5 s ago |
| *Stale* reading | 5–10 s |
| *Lost* | > 10 s with the receivers still operational |

| Status | Meaning |
| --- | --- |
| `no_receivers` | No COM ports selected or connected |
| `system_fault` | Ports are selected but **no** receiver is operational. A missing child cannot be told apart from missing hardware |
| `searching` | Receivers are operational but the beacon has not been seen yet |
| `tracking` | Both receivers have fresh readings. Position and zone are estimated |
| `partial` | Only one receiver has a fresh reading. **Coverage only**, no position |
| `stale` | Last readings are 5–10 s old |
| `signal_lost` | The beacon was seen before but not for > 10 s while the receivers kept working |

The **last known position** (the last two-station estimate) and the last zone are kept, with timestamps. The map shows them as a ghost marker during stale, lost and fault states, and the system never pretends the child is still there.

## 6. Estimate quality

Quality is a rule-based label, not a statistical accuracy percentage.

- Start at **Good**.
- **Low** if only one receiver is fresh, or not every receiver is operational.
- −1 if the readings are older than 60% of the fresh timeout.
- −1 if the RSSI standard deviation is > 3.5 dB, and −2 if it is > 6 dB.
- −1 if fewer than 4 samples have been collected.
- Capped at **Moderate** while the parameters are uncalibrated.
- **Unavailable** if there are no fresh detections.

The reasons are shown next to the label in the child panel.

## 7. Calibration

The Stations → Calibration wizard offers two modes:

- **RSSI at 1 m.** Place the transmitter exactly 1 m from the station, with nothing in between and the same orientation as in use. Collect at least 10 samples. The **median** becomes A for that station. The spread is shown live and graded: good ≤ 2.5 dB, fair ≤ 5 dB, poor above. Warnings are raised for a spread > 5 dB, no samples in 12 s, the station offline, or a 1 m median stronger than −35 dBm (too close, or wrong distance).
- **Path-loss exponent.** At a known distance d ≠ 1 m, with A already calibrated: n = (A − RSSI_median) / (10 · log10(d)).

Results are stored in `calibration_records` and applied to the station, which is then marked calibrated. You can also enter parameters manually or reset a station to the defaults.

## 8. What this method cannot do

- No 2D position: only distance along A–B and nearness to a station.
- Accuracy depends heavily on the environment. People's bodies absorb 2.4 GHz signals strongly, so crowds change the readings.
- Two receivers cannot cover a building. A real deployment would need many receivers and a different method, such as fingerprinting or trilateration with three or more anchors. See [LIMITATIONS_AND_FUTURE_WORK.md](LIMITATIONS_AND_FUTURE_WORK.md).
