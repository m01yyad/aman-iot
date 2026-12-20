# Localization method

AMAN estimates **where along the line between Station A and Station B** the transmitter is, and which station it is closest to. With two receivers this is a one-dimensional estimate. It is **not** 2D trilateration: the position perpendicular to the A–B line cannot be determined, and the map draws it as a band rather than a point.

All functions described here live in `backend/app/services/localization.py` (pure maths) and `tracking_engine.py` (state). The default values can be changed on the Settings page.

## 1. Signal processing (per station)

Each detection's RSSI goes through these steps, in this order. All the parameters are on the Settings page.

1. **Validation.** RSSI must be an integer in [−120, −1] dBm. Invalid values are rejected by the parser.
2. **Spike rejection (median absolute deviation).** The sample is compared with the median of the last 9 raw samples. It counts as an outlier when it is further away than max(k · 1.4826 · MAD, floor), with k = 3 and floor = 8 dB by default (k = 0 turns this off). The floor stops a very steady signal, whose MAD is close to zero, from rejecting ordinary 2–3 dB jitter.
   - An **isolated** outlier is dropped, and the reason is shown on the Diagnostics page.
   - **Two outliers in a row in the same direction** are a real change, because the person moved. They are accepted and the windows restart at the new level, so sustained movement is never filtered away.
3. **Rolling median** of the last 5 accepted samples (window 1 = off).
4. **Exponential moving average** of that median.

   smoothed_t = α · median_t + (1 − α) · smoothed_(t−1),  with α = 0.2 by default

   A higher α reacts faster but is noisier. The first sample initialises the filter.

After a gap longer than the freshness timeout, the station's filter starts again, so old readings do not bias new ones.

These defaults assume the **v3 station firmware**, which sends a reading about every 400 ms per station (see [HARDWARE_AND_FIRMWARE.md](HARDWARE_AND_FIRMWARE.md)). With the original firmware, which sends one reading every 2.5 s, a 5-sample median covers about 12 s, so the marker reacts slowly.

Databases created before this version have their saved EMA α, median window and outlier value replaced by the new defaults once (`settings_version` 2). All other saved settings are kept.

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

## 3b. 2-D position with a third receiver (Station C)

Two distance circles cross at two mirror-image points, so two receivers cannot give a 2-D position. A third receiver placed **off** the A–B line removes that ambiguity. AMAN supports one as **Station C**. It can be the laptop's own Bluetooth adapter (see [HARDWARE_AND_FIRMWARE.md](HARDWARE_AND_FIRMWARE.md)) or any extra station that reports in the same format.

When A, B and at least one more receiver are all fresh, and their map positions are not on one line (offset ≥ 0.3 m), the engine computes:

1. **Scale.** Metres per map unit = D / |AB| on the map, so Station C must be dragged to its real place in **Edit stations**.
2. **Distances.** dᵢ from each receiver's smoothed RSSI and its own A and n. Each receiver is calibrated separately, which matters because the laptop's radio reads different RSSI values from an ESP32.
3. **Weighted least squares.** The position p minimises Σ ((|p − sᵢ| − dᵢ) / σᵢ)², where σᵢ comes from the distance-error formula in section 2. The solver is Gauss–Newton, starting from the 1/d²-weighted centroid, with light damping and at most 2 m per step.
4. **Uncertainty.** The radius σ = √((Cxx + Cyy)/2), from the covariance C = (JᵀWJ)⁻¹. It is enlarged by √(χ²/(n−2)) when the circles disagree more than their σ explains, and clamped to 0.2–5 m. The map draws it as a circle.
5. **Bounds.** The result is clamped to the receivers' bounding box plus max(1 m, 25 % of its size), so one bad reading cannot send the marker across the map.
6. **Zone.** The zone follows the nearest-station selector (section 4), in both 1-D and 2-D.

If the third receiver goes stale, the estimate falls back to the A–B line automatically, and the quality reasons say so. The 1-D values (rel, distance from A) are still computed in 2-D mode, so the evaluation tools keep working. 2-D can be switched off in **Settings**.

## 4. Nearest station and zones (hysteresis)

The nearest station is chosen by `NearestStationSelector` (`backend/app/services/stability.py`). It compares **calibrated levels**: each station's filtered RSSI minus its own 1 m reference, so stations with different radios can be compared.

- **Measurement cycle.** A cycle ends once every fresh station has sent a new sample. Decisions are only made at the end of a cycle, so one fast station cannot vote several times.
- **Switching.** Another station must be at least **8 dB** stronger than the current one for **3 consecutive cycles**. One weaker cycle resets the count.
- **Signal lost.** When the current station is no longer fresh (no detection within the freshness timeout, or receiver offline), the strongest fresh station takes over immediately.
- **Ambiguous readings.** The previous station is kept and marked **uncertain** when another station is stronger but not yet by the margin, or is within half the margin (4 dB) of it.
- **Diagnostics.** Every switch is recorded with its time and reason, for example *"Station_B stronger than Station_A by 9.2 dB for 3 consecutive cycles"*. The last 15 are shown on the Diagnostics page.

| Condition | Zone |
| --- | --- |
| Station X selected and not uncertain | Near Station X |
| Selected station uncertain | Between stations (overlap) |
| only A detects (fresh) | Station A coverage (no position) |
| only B detects (fresh) | Station B coverage (no position) |
| A and B not both fresh, but some receiver is | Coverage of the selected (or closest) fresh receiver |

The older zone-threshold settings (`zone_threshold_db`, `zone_hysteresis_db`, `zone_confirm_count`) are still stored but are no longer used.

## 4b. Marker smoothing and stationary detection

The raw position (a point on the A–B line, or the 2-D fix) goes through `PositionSmoother` before it is drawn. Positions are in metres.

1. **Smoothing.** The marker closes a fraction α = 0.35 of the gap to the raw estimate every 0.5 s. The step is scaled by elapsed time, so the smoothing does not depend on how often readings arrive.
2. **Speed limit.** The marker never moves faster than 2 m/s, which is enough for a running child. This stops it teleporting between stations because of one bad estimate.
3. **Deadband.** Moves smaller than 0.25 m are not drawn. The internal position still follows, so slow drift builds up and is shown once it passes the deadband.
4. **Stationary detection.** The transmitter counts as stationary when the raw estimates over the last 3 s spread less than 0.5 m (RMS) **and** every station's filtered RSSI changed by less than 3 dB. While stationary, smoothing is 0.3× and the deadband doubles. Three consecutive estimates further than max(2 × deadband, spread) from the marker count as real movement, and normal tracking resumes.
5. **Honesty.** The marker is never locked. The distance between the marker and the raw estimate (`lag_m`) is shown on the Diagnostics page and **added to the uncertainty** circle or band, so the delay is visible rather than hidden.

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

- **RSSI at 1 m.** Place the transmitter exactly 1 m from the station, with nothing in between and the same orientation as in use. Collect at least 20 samples. The **median** becomes A for that station. The spread is shown live and graded: good ≤ 2.5 dB, fair ≤ 5 dB, poor above. Warnings are raised for a spread > 5 dB, no samples in 12 s, the station offline, or a 1 m median stronger than −35 dBm (too close, or wrong distance).
- **Path-loss exponent.** At a known distance d ≠ 1 m, with A already calibrated: n = (A − RSSI_median) / (10 · log10(d)).

Results are stored in `calibration_records` and applied to the station, which is then marked calibrated. You can also enter parameters manually or reset a station to the defaults.

## 8. What this method cannot do

- With two receivers there is no 2-D position, only distance along A–B and nearness to a station. A third receiver gives a 2-D estimate (section 3b), but with three receivers a few metres apart it is still only as good as the RSSI, typically 1–2 m off indoors.
- Accuracy depends heavily on the environment. People's bodies absorb 2.4 GHz signals strongly, so crowds change the readings.
- Two receivers cannot cover a building. A real deployment would need many receivers and a different method, such as fingerprinting or trilateration with three or more anchors. See [LIMITATIONS_AND_FUTURE_WORK.md](LIMITATIONS_AND_FUTURE_WORK.md).
