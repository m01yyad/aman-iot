# Limitations and future work

## Limitations

### Localization

- **1-D with two receivers, rough 2-D with three.** With A and B only, AMAN estimates the position along the A–B line and which station is nearer. With a third receiver (Station C, for example the laptop's Bluetooth), it estimates a 2-D position by trilateration. That position is only as good as the RSSI, and the laptop must stay where Station C is drawn on the map. Height, and anything outside the receivers' coverage, cannot be determined.
- **RSSI is noisy and environment-dependent.** Human bodies (2.4 GHz is strongly absorbed by water), multipath, antenna orientation, the board's own variation and Wi-Fi interference can each shift RSSI by several dB. The log-distance model is an approximation, and distances can be off by tens of percent even after calibration.
- **Uncalibrated defaults.** A = −59 dBm and n = 2.5 are generic values until each station is calibrated in the actual room.
- **Update rate.** The original firmware scans for 2 s and then waits 0.5 s, giving about 0.4 samples per second per station. Movement shows up after a few seconds, and fast movement is smoothed out.
- **Quality is qualitative.** The Good, Moderate and Low labels come from rules, not from a validated error model.
- **No measured accuracy yet.** The evaluation tooling exists, but this repository contains no experimental results. See [TESTING_AND_EVALUATION.md](TESTING_AND_EVALUATION.md).

### System

- **One tag.** The receiver firmware matches one hard-coded name and UUID (`AMAN_CHILD_001`). The database supports several devices, but several tags at once would need firmware changes.
- **USB-tethered receivers.** The stations must be plugged into the laptop, which limits their placement to cable length.
- **Single laptop, single operator session.** There are no user accounts or authentication, so the server is bound to localhost on purpose. Exposing it on a network would require authentication and TLS first.
- **No tag security.** BLE advertisements can be observed and spoofed by anyone nearby. A real product would need rotating identifiers or encrypted payloads.
- **Battery.** The transmitter's battery level is not reported.
- **Face recognition is a demo.** Cameras A, B and C are three map positions that share one laptop webcam. The small face-api.js model is fine for a demo in good light, but it is not reliable for children in crowds (pose, masks, lighting, look-alike siblings). A match must always be confirmed by a person. It has not been evaluated for accuracy.
- **Conceptual map.** The floor plan is an original schematic inspired by the Prophet's Mosque. It is not to scale and not an architectural plan.

### Hardware verification

At the time of writing, real-hardware testing covered Station A end to end. Station B and dual-station operation have not been tested yet; see the verification table in [TESTING_AND_EVALUATION.md](TESTING_AND_EVALUATION.md).

## Future work

| Area | Idea |
| --- | --- |
| Coverage | Three or more receivers with weighted trilateration or least squares, then **fingerprinting** (an RSSI map collected per location) with k-NN or a particle filter |
| Connectivity | **MQTT over Wi-Fi** receivers (the `StationDataSource` interface already allows a new source without changing the engine or UI), so receivers can be placed anywhere with PoE or USB power |
| Firmware | Upload and validate the v2 firmware (heartbeat, BLE recovery). Optionally aggregate RSSI per scan, use a shorter scan window or continuous scanning for a higher sample rate, and support several tags with an allow-list |
| Tags | Wristband form factor, battery reporting, rotating IDs (privacy), a button-triggered SOS advertisement |
| Filtering | Kalman filter with a motion model, per-station adaptive noise estimate, orientation-aware calibration |
| Operations | Multi-operator accounts with roles, audit log, shift handover, export of case reports to PDF |
| Integration | Gate-level receivers linked to the guard post's radio or display. Integration with the official lost-and-found process |
| Evaluation | Larger experiments at different crowd densities. Compare against a UWB ground-truth system |
| Deployment | Packaged installer (PyInstaller), Windows service, automatic start |
