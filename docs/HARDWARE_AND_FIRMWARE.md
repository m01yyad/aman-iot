# Hardware, serial protocol and firmware

## Hardware

| Role | Board | Firmware | Connection |
| --- | --- | --- | --- |
| Child transmitter | ESP32 DevKit V1 | `firmware/Aman_Child/Aman_Child.ino` | Power bank only |
| Receiver Station A | ESP32 DevKit V1 | `firmware/Aman_Station_A/Aman_Station_A.ino` | USB to laptop (CP210x) |
| Receiver Station B | ESP32 DevKit V1 | `firmware/Aman_Station_B/Aman_Station_B.ino` | USB to laptop (CP210x) |

`firmware/Aman_BLE_Test/` is the original BLE scanner sketch used during development.

No extra hardware is needed. Place the receivers a few metres apart (4 m by default), measure the real distance, and enter it on the map with **Edit stations**. The transmitter is carried by the "child" anywhere around and between the stations.

### Transmitter (`Aman_Child.ino`)

- BLE device name: `AMAN_CHILD_001`
- Service UUID: `12345678-1234-1234-1234-123456789abc`
- Advertising interval: 160–320 units (100–200 ms)
- Prints `AMAN CHILD BEACON` / `BLE Broadcasting Started` once. AMAN recognises this banner. If the transmitter is plugged in by mistake, Diagnostics warns that the port is the transmitter, not a receiver.

### Receivers (`Aman_Station_A.ino`, `Aman_Station_B.ino`)

These sketches are identical except for `STATION_NAME` and the boot banner. They run an active BLE scan (interval 100, window 95) and match the transmitter by name **or** service UUID.

### Optional third receiver: the laptop's Bluetooth (Station C)

No extra hardware or firmware is needed. With **Stations → Laptop Bluetooth (Station C)** switched on (hardware mode only), the backend scans with the computer's own Bluetooth adapter through the `bleak` library (`backend/app/services/ble_scanner.py`):

- It uses the same matching as the ESP32 sketches: the name `AMAN_CHILD_001` or the service UUID, or the MAC set in *Settings → Accept only this transmitter MAC*. All other advertisements are ignored and not stored.
- It mimics one ESP32 scan per 2.5 s window: it emits `SCAN_STARTED`, then one `DETECTION` with the median RSSI of the window, or `NOT_DETECTED`. RSSI values of −127 and 0 mean "not available" on Windows and are discarded.
- Its readings are real radio measurements, so they are tagged as hardware data. The scanner never runs in simulation mode.
- If Bluetooth is off or missing, Station C shows an error with the fix and retries every 5 s. Station A and Station B are unaffected.

For a 2-D position, place the laptop off the A–B line (1.5–3 m from the middle of A–B works well). Then drag **Station C** to the same place on the map in *Edit stations* and calibrate it at 1 m like the other stations. On the development laptop (Intel Wireless Bluetooth), Windows reported the beacon about once every 1–2 s, so almost every 2.5 s window contained a reading.

## Serial protocol (as implemented by the original firmware)

Settings: 115200 baud, 8N1, lines end in `\r\n`.

```
AMAN - Station A Starting                 <- once, at boot (identifies the station)
Scanning for child...                     <- start of every 2 s scan
==============================            <- detection block, printed for each matching advertisement
CHILD DETECTED
Station: Station_A
Child ID: AMAN_CHILD_001
MAC: d4:e9:f4:b4:d8:96
RSSI: -64 dBm
==============================
Child NOT detected in this scan           <- only if nothing matched during the scan
```

The loop is: print `Scanning for child...`, scan for 2 s (detections are printed from the BLE callback during the scan), print `Child NOT detected...` if nothing was found, clear the results, then wait 500 ms. This gives roughly one scan cycle every 2.5 s per station. One scan can produce several detection blocks back to back, because active scanning reports both the advertisement and the scan response.

### How the parser treats this output

`backend/app/services/serial_parser.py` is an incremental state machine. It is fed raw bytes and returns typed events.

| Input | Event |
| --- | --- |
| `AMAN - Station X Starting` | `BOOT`, which identifies the station |
| `Scanning for child...` | `SCAN_STARTED`, which proves the station is alive even when the child is absent |
| Separator, `CHILD DETECTED`, fields, separator | `DETECTION` with station, child ID, MAC and RSSI |
| `Child NOT detected in this scan` | `NOT_DETECTED` |
| `AMAN_HB station=...` (v2) | `HEARTBEAT` |
| ESP32 ROM boot lines (`rst:`, `ets `, `load:` …) | ignored |
| Block interrupted by a reboot, a new scan or a new block | finished early if complete, otherwise `MALFORMED` |
| Field outside a block, missing fields, RSSI outside −120…−1, invalid MAC or station ID | `MALFORMED` with a reason |
| More than 10% control or replacement characters, or a line over 512 bytes with no newline | `MALFORMED` ("garbled", "line too long") |

Bytes split across reads are reassembled, so feeding the output one byte at a time gives the same result as feeding it all at once (this is tested). The test fixture `backend/tests/fixtures/station_a_boot_capture.log` is a real 48 KB capture from Station A. It contains 2,060 fast-loop scan lines, ROM boot noise, the boot banner and real detections.

### Serial connection behaviour

- Ports are opened with DTR and RTS held low, so opening a port does **not** reset the board.
- When "Restart board on connect" is enabled, AMAN pulses RTS for 120 ms to restart the board and read its banner. It then drains the input buffer twice to discard the USB driver's backlog.
- Each port has its own reader thread with exponential-backoff reconnection (1 → 10 s).
- Errors are classified as follows:
  - **Port in use.** Windows `PermissionError` / "Access is denied".
  - **Unplugged.** `ClearCommError`, "device does not recognize the command" and similar.
  - **Not found.**
- A station counts as **online** only while serial data keeps arriving. After 8 s of silence it is marked **silent** (configurable). This is how AMAN tells a disconnected receiver apart from a missing child.

## Firmware review

The original firmware works with AMAN **unchanged**, and you do not need to re-upload anything. A review found the following points. None of them stops the system from working.

| # | Observation | Impact | Addressed in |
| --- | --- | --- | --- |
| 1 | No periodic heartbeat. Station identity is only printed at boot | AMAN has to restart the board to identify it, or wait for the first detection | Backend (RTS reset, plus identification from `Station:` lines) and v2 (`AMAN_HB`) |
| 2 | A stuck BLE stack makes `start(2)` return immediately, flooding the serial port with `Scanning for child...` (observed: about 2,000 lines in a few seconds) | No detections until reset | Backend diagnostics hint and Restart button; v2 detects it and reinitialises BLE or restarts |
| 3 | Several detection blocks per scan for the same device | Duplicate samples | Backend de-duplicates; v2 prints at most one block per scan |
| 4 | Child ID is hard-coded in the receiver | Only one tag is supported | Documented limitation |
| 5 | Detections are printed from the BLE callback task while `loop()` prints too | In theory, lines could interleave | In practice `loop()` is blocked during the scan; the parser rejects any broken blocks |

### Optional v2 firmware (`firmware/v2/`)

`Aman_Station_A_v2.ino` and `Aman_Station_B_v2.ino` keep **exactly the same human-readable output** and add three things:

1. A heartbeat line every 5 s: `AMAN_HB station=Station_A fw=2 uptime=123 scans=45 det=30 fails=0`.
2. Scan-failure recovery. After 5 consecutive scans shorter than 300 ms, the board prints `AMAN_WARN ... msg=scan_failing_reinit_ble` and re-initialises BLE. After 15, it restarts.
3. At most one detection block per scan.

Both sketches were compiled for *ESP32 Dev Module* with Arduino-ESP32 core 3.3.12 (82% flash). They have **not** been uploaded to the boards or tested on hardware. The original sketches stay in `firmware/` and in git history. To use v2, upload `Aman_Station_A_v2` to the Station A board and `Aman_Station_B_v2` to the Station B board. The transmitter does not change.

### v3 firmware: fast sampling (`firmware/v3/`), recommended for stable tracking

**Problem.** The original sketch scans for 2 s, then waits 500 ms. The BLE library reports each device only **once per scan**, so each station sends at most one RSSI reading every ~2.5 s. Medians and confirmation rules then become very slow.

**What v3 changes** (`Aman_Station_A_v3`, `Aman_Station_B_v3`, `Aman_Station_C_v3`; identical except the station name):

- It scans **continuously** (interval 100 ms, window 95 ms) with **duplicate reports enabled**, so every advertisement from the beacon is received. The beacon advertises every 100–200 ms.
- It collects the RSSI of every packet in a **400 ms window** and prints **one aggregated reading per window: the median**. That is about 2.5 readings per second per station, versus 0.4 before.
- **Same output format** as the original (`Scanning for child...` + the `CHILD DETECTED` block, or `Child NOT detected in this scan`). The backend parser is unchanged, and its one-detection-per-scan de-duplication still applies, which is why exactly one block is printed per window.
- It sends a heartbeat every 5 s: `AMAN_HB station=Station_A fw=3 uptime=… windows=… samples=… rate=…`, where `rate` is beacon packets per second.

**Station C.** Use `Aman_Station_C_v3` on the extra ESP32. It must be **connected to the laptop by USB** like A and B, because results only travel over the serial cable. Turn off the laptop Bluetooth scanner in Settings when an ESP32 Station C is used, because both report as `Station_C`.

All three compile for *ESP32 Dev Module* with Arduino-ESP32 core 3.3.12 and the **default** partition scheme (82% flash). They have **not** been uploaded or tested on the boards yet. The child beacon firmware does not change.
