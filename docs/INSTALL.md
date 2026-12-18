# Installation, running and troubleshooting

## Requirements

| Requirement | Version | Notes |
| --- | --- | --- |
| Windows | 10 or 11 | macOS/Linux also work with the manual commands below |
| Python | 3.11 or newer | Tested with 3.13.1 |
| Node.js | 18 or newer (LTS) | Tested with 23.4 / npm 10.9. Only needed to build the dashboard |
| USB-UART driver | CP210x (Silicon Labs) or CH340 | Usually installed automatically |
| Browser | Edge or Chrome | Any modern browser works |

An internet connection is needed **once**, for `setup.bat` to download the Python and npm packages. After that, AMAN runs fully offline. The fonts are bundled, so nothing is loaded from a CDN.

## Windows scripts

| Script | What it does |
| --- | --- |
| `setup.bat` | Checks for Python and Node and creates `backend\.venv`. It then installs `backend\requirements-dev.txt`, runs `npm install` and `npm run build`, and creates the SQLite database in `backend\data\aman.db`. It also copies `.env.example` to `.env`. Safe to re-run |
| `start.bat` | Starts the server on `127.0.0.1:8000` and opens the browser. If the port is already in use, it tells you instead of crashing. Close the window to stop AMAN |
| `dev.bat` | Opens two windows: the backend with auto-reload on :8000 and the Vite dev server with hot reload on :5173. `dev.bat test` runs pytest and the TypeScript type-check |

## Manual commands

```bash
# backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m app --init-db           # create + seed database
python -m app                     # serve API + built dashboard on 127.0.0.1:8000
python -m pytest                  # run tests

# frontend
cd frontend
npm install
npm run build                     # production build into frontend/dist (served by the backend)
npm run dev                       # dev server on :5173, proxies /api and /ws to :8000
npm run typecheck
```

## Configuration

Startup settings are read from environment variables or from a `.env` file in the project root (see `.env.example`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `AMAN_HOST` | `127.0.0.1` | Interface to bind to. Keep the loopback address so AMAN is not reachable from the network |
| `AMAN_PORT` | `8000` | HTTP port |
| `AMAN_DB_PATH` | `backend/data/aman.db` | SQLite file. Relative paths are resolved from the project folder |
| `AMAN_FRONTEND_DIST` | `frontend/dist` | Built dashboard |
| `AMAN_LOG_LEVEL` | `info` | `debug`, `info`, `warning` |

All other settings, such as the EMA alpha, timeouts, zone thresholds, alert cooldown, retention and baud rate, are changed on the **Settings** page and stored in the database.

## Connecting the receivers

1. Plug both receiver ESP32s into the laptop with **data** USB cables. Some cables only carry power.
2. Close the Arduino IDE Serial Monitor and Serial Plotter, and any other terminal using the ports.
3. Open **Stations → Serial ports**, tick both COM ports and press **Connect selected**.
4. With "Restart board on connect" enabled (the default), AMAN pulses the board's reset line and reads the boot banner to learn which station the board is. Once data arrives, each row shows `Station_A (boot)` or `Station_B (boot)`. Every detection block also contains `Station: Station_X`, so identification works even without the reset.
5. Optionally, set *Expected station* for each port. If the firmware reports a different identity, the firmware's identity wins and a warning is shown.

AMAN only opens the ports you select. It remembers your choice and reconnects to those ports on the next start. You can turn this off in Settings.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| "COMx is already in use by another program" | The Arduino Serial Monitor/Plotter, PuTTY or another AMAN instance has the port open. Close it. AMAN retries automatically, with backoff of up to 10 s |
| No COM port is listed | It is a charge-only cable, or the CP210x/CH340 driver is missing. Try another cable, install the driver, then press **Refresh ports** |
| "Device disconnected" / port disappears | The USB cable was unplugged or the board reset. Plug it back in. AMAN reconnects by itself |
| Garbled characters in Diagnostics | Wrong baud rate (the firmware uses 115200), or the board is booting. Press **Restart board** |
| Thousands of `Scanning for child...` lines per second | The board's BLE stack got stuck in a fast scan loop (seen during testing). Press **Restart board**. The optional v2 firmware recovers from this automatically |
| Both ports report the same station | Both boards run the same sketch. Upload `Aman_Station_A.ino` to one board and `Aman_Station_B.ino` to the other |
| Station connected but child never detected | The transmitter is not powered, is out of range, or does not run `Aman_Child.ino`. Diagnostics shows `Child NOT detected in this scan` for every scan |
| Status shows **Partial / single-station coverage** | Only one receiver is operational. The system reports coverage only and does not estimate a position |
| Status shows **System fault** | No receiver is operational, so a missing child cannot be told apart from a missing receiver. Check the cables |
| "Port 8000 is already in use" when starting | AMAN is already running (open the browser), or another program uses the port. Set `AMAN_PORT` in `.env` |
| Dashboard says "Frontend build not found" | Run `setup.bat`, or `npm run build` in `frontend/` |
| Camera: "permission denied" | Allow camera access in the browser's site settings. The camera page is optional |
| Camera: "in use" | Another application, such as Teams or Zoom, is using the webcam |
