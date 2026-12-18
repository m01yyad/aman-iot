"""Concurrent USB-serial data source for the AMAN receiving stations.

Each user-selected COM port is read by its own background thread
(:class:`PortWorker`), so serial I/O never blocks the FastAPI event loop and
both stations are read concurrently. Workers:

* open only ports the operator selected (never scan-open other ports);
* flush stale bytes buffered by the OS driver before reading;
* optionally pulse the ESP32 auto-reset line once so the station prints its
  boot banner (``AMAN - Station A Starting``) and identifies itself;
* identify the station from its own output (boot banner / detection block),
  never from the COM number;
* retry automatically with exponential back-off when the port is busy,
  missing or unplugged;
* keep separate counters, timestamps and logs for diagnostics.

The manager prevents two ports from claiming the same station id and turns
parsed lines into :class:`~app.services.observations.Observation` objects.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Protocol

from .observations import (
    DataMode,
    LinkState,
    LinkStatus,
    Observation,
    ObservationKind,
    ObservationSink,
    StationDataSource,
)
from .serial_parser import ParsedEvent, ParsedKind, SerialLineParser

log = logging.getLogger("aman.serial")

KNOWN_USB_UART: dict[tuple[int, int | None], str] = {
    (0x10C4, 0xEA60): "Silicon Labs CP210x (common on ESP32 boards)",
    (0x1A86, 0x7523): "WCH CH340 (common on ESP32 boards)",
    (0x1A86, 0x55D4): "WCH CH9102 (common on ESP32 boards)",
    (0x0403, 0x6001): "FTDI FT232",
    (0x0403, 0x6015): "FTDI FT231X",
    (0x303A, None): "Espressif native USB",
}


class SerialLike(Protocol):
    """Subset of ``serial.Serial`` used by the worker (allows fakes in tests)."""

    in_waiting: int
    dtr: bool
    rts: bool

    def read(self, size: int = 1) -> bytes: ...
    def reset_input_buffer(self) -> None: ...
    def close(self) -> None: ...


SerialFactory = Callable[[str, int], SerialLike]


def open_pyserial(port: str, baud: int) -> SerialLike:
    """Open a real serial port without toggling the ESP32 reset lines."""
    import serial  # local import keeps tests free of hardware dependencies

    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.25
    # Pre-set the modem lines so opening the port does not reset the board.
    ser.dtr = False
    ser.rts = False
    ser.open()
    return ser


def list_serial_ports() -> list[dict[str, Any]]:
    """Enumerate COM ports (does not open them)."""
    from serial.tools import list_ports

    result = []
    for p in sorted(list_ports.comports(), key=lambda x: x.device):
        chip = None
        if p.vid is not None:
            chip = KNOWN_USB_UART.get((p.vid, p.pid)) or KNOWN_USB_UART.get((p.vid, None))
        result.append(
            {
                "device": p.device,
                "description": p.description,
                "hwid": p.hwid,
                "manufacturer": p.manufacturer,
                "vid": p.vid,
                "pid": p.pid,
                "serial_number": p.serial_number,
                "usb_chip": chip,
                "likely_esp32": chip is not None,
            }
        )
    return result


def classify_serial_error(exc: BaseException, port: str) -> tuple[str, str]:
    """Translate a PySerial/OS error into (message, troubleshooting hint)."""
    text = f"{type(exc).__name__}: {exc}"
    low = text.lower()
    # Disconnect signatures first: Windows reports an unplugged device as
    # 'ClearCommError failed (PermissionError(13, ...does not recognize...))'.
    if any(k in low for k in ("semaphore", "clearcommerror", "getoverlappedresult", "does not recognize", "device reports readiness", "readfile failed", "writefile failed", "i/o error", "device disconnected")):
        return (
            f"{port} was disconnected.",
            "The USB cable was unplugged or the board lost power. Reconnect it; AMAN retries automatically. "
            "Use a data-capable USB cable (some cables are charge-only).",
        )
    if "permissionerror" in low or "access is denied" in low or "errno 13" in low:
        return (
            f"{port} is already in use by another program.",
            "Close the Arduino IDE Serial Monitor/Plotter (or any terminal using this port). "
            "AMAN keeps retrying and connects automatically once the port is free.",
        )
    if "filenotfounderror" in low or "cannot find the file" in low or "no such file" in low:
        return (
            f"{port} was not found.",
            "The board is unplugged or Windows assigned a different COM number. "
            "Re-plug the USB cable, press 'Refresh ports' and re-select the port.",
        )
    return (f"Serial error on {port}: {text}", "Check the cable, the driver (CP210x/CH340) and that the board is powered.")


class PortState(str, Enum):
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RETRYING = "retrying"
    STOPPED = "stopped"


@dataclass(slots=True)
class PortSelection:
    port: str
    expected_station: str | None = None


class PortWorker(threading.Thread):
    """Reads one serial port in a background thread."""

    SILENCE_WARNING_S = 6.0
    SCAN_SUBMIT_INTERVAL_S = 0.5

    def __init__(
        self,
        port: str,
        manager: "SerialManager",
        *,
        expected_station: str | None = None,
        baud: int = 115200,
        serial_factory: SerialFactory = open_pyserial,
        identify_on_connect: bool = True,
        clock: Callable[[], float] = time.time,
    ) -> None:
        super().__init__(name=f"serial-{port}", daemon=True)
        self.port = port
        self.manager = manager
        self.expected_station = expected_station
        self.baud = baud
        self.serial_factory = serial_factory
        self.identify_on_connect = identify_on_connect
        self.clock = clock

        self._stop_event = threading.Event()
        self._reset_requested = threading.Event()
        self._reconnect_requested = threading.Event()
        self._lock = threading.Lock()
        self._ser: SerialLike | None = None
        self.parser = SerialLineParser()

        self.state = PortState.CONNECTING
        self.message: str | None = "Opening port..."
        self.hint: str | None = None
        self.connected_since: float | None = None
        self.started_at = clock()
        self.identified_station: str | None = None
        self.identified_via: str | None = None
        self.conflict: str | None = None
        self.child_banner_seen = False
        self.last_rx: float | None = None
        self.last_line: str | None = None
        self.last_firmware_warning: dict[str, Any] | None = None
        self.last_detection: dict[str, Any] | None = None
        self.counters = {
            "bytes": 0,
            "lines": 0,
            "detections": 0,
            "malformed": 0,
            "ignored": 0,
            "scans": 0,
            "not_detected": 0,
            "boots": 0,
            "connects": 0,
            "errors": 0,
            "duplicates": 0,
        }
        # MACs already reported in the current scan: active scanning reports the
        # advertisement and the scan response separately, so one scan can print
        # several blocks for the same device. Only the first is used as a sample.
        self.seen_in_scan: set[str] = set()
        self.raw_log: deque[dict[str, Any]] = deque(maxlen=400)
        self.parsed_log: deque[dict[str, Any]] = deque(maxlen=200)
        self._scan_times: deque[float] = deque(maxlen=64)
        self._last_scan_submit = 0.0

    # ----------------------------------------------------------- properties
    @property
    def effective_station(self) -> str | None:
        if self.conflict:
            return None
        return self.identified_station or self.expected_station

    @property
    def is_connected(self) -> bool:
        return self.state == PortState.CONNECTED

    def scan_rate(self, window_s: float = 5.0) -> float:
        now = self.clock()
        with self._lock:
            recent = [t for t in self._scan_times if now - t <= window_s]
        return len(recent) / window_s

    # -------------------------------------------------------------- control
    def stop(self) -> None:
        self._stop_event.set()

    def request_reset(self) -> None:
        self._reset_requested.set()

    def request_reconnect(self) -> None:
        self._reconnect_requested.set()

    def clear_logs(self) -> None:
        with self._lock:
            self.raw_log.clear()
            self.parsed_log.clear()
            for k in self.counters:
                self.counters[k] = 0

    # ----------------------------------------------------------------- loop
    def run(self) -> None:  # pragma: no cover - exercised via tests with fakes
        backoff = 1.0
        while not self._stop_event.is_set():
            self._set_state(PortState.CONNECTING, "Opening port...", None)
            try:
                ser = self.serial_factory(self.port, self.baud)
            except Exception as exc:  # noqa: BLE001 - classify any open failure
                msg, hint = classify_serial_error(exc, self.port)
                self.counters["errors"] += 1
                self._set_state(PortState.RETRYING, msg, hint + f" Next retry in {backoff:.0f} s.")
                self.manager._notify_change()
                self._wait(backoff)
                backoff = min(backoff * 2, 10.0)
                continue

            backoff = 1.0
            self._ser = ser
            try:
                self._on_open(ser)
                while not self._stop_event.is_set():
                    if self._reconnect_requested.is_set():
                        self._reconnect_requested.clear()
                        break
                    if self._reset_requested.is_set():
                        self._reset_requested.clear()
                        self._pulse_reset(ser)
                    waiting = ser.in_waiting
                    data = ser.read(max(1, min(waiting, 4096)))
                    if data:
                        self._handle_bytes(data)
            except Exception as exc:  # noqa: BLE001 - any read error means disconnect
                msg, hint = classify_serial_error(exc, self.port)
                self.counters["errors"] += 1
                self._set_state(PortState.RETRYING, msg, hint)
                log.warning("%s: %s", self.port, msg)
            finally:
                self._close()
                self.manager._notify_change()
            if not self._stop_event.is_set():
                self._wait(backoff)
        self._set_state(PortState.STOPPED, "Stopped", None)

    def _wait(self, seconds: float) -> None:
        self._stop_event.wait(seconds)

    def _drain(self, ser: SerialLike) -> None:
        """Discard bytes buffered by the USB-serial driver/chip.

        Observed on real hardware: data produced before the port was opened
        can still arrive right after the first flush. Stale detections must
        never be timestamped as fresh, so flush twice with a short gap.
        """
        for _ in range(2):
            try:
                ser.reset_input_buffer()
            except Exception:  # noqa: BLE001
                return
            time.sleep(0.05)

    def _on_open(self, ser: SerialLike) -> None:
        self._drain(ser)
        self.parser = SerialLineParser()
        self.connected_since = self.clock()
        self.counters["connects"] += 1
        self._set_state(PortState.CONNECTED, "Connected - waiting for data", None)
        log.info("%s opened at %d baud", self.port, self.baud)
        if self.identify_on_connect:
            self._pulse_reset(ser)
        self.manager._notify_change()

    def _pulse_reset(self, ser: SerialLike) -> None:
        """Pulse EN via RTS (same as pressing the board's EN/RST button)."""
        try:
            ser.dtr = False
            ser.rts = True
            time.sleep(0.12)
            ser.rts = False
            # The ROM boot text starts ~30 ms after release; the AMAN banner
            # arrives ~340 ms later, so a quick drain here keeps the banner
            # while dropping anything buffered during the pulse.
            try:
                ser.reset_input_buffer()
            except Exception:  # noqa: BLE001
                pass
            self.parser = SerialLineParser()
            self._log_raw("[AMAN] Restart pulse sent to board (reading boot banner)")
        except Exception as exc:  # noqa: BLE001
            self._log_raw(f"[AMAN] Could not pulse reset line: {exc}")

    def _close(self) -> None:
        ser, self._ser = self._ser, None
        self.connected_since = None
        if ser is not None:
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass

    def _set_state(self, state: PortState, message: str | None, hint: str | None) -> None:
        self.state = state
        self.message = message
        self.hint = hint

    # ------------------------------------------------------------ handling
    def _log_raw(self, line: str) -> None:
        with self._lock:
            self.raw_log.append({"t": self.clock(), "line": line})

    def _handle_bytes(self, data: bytes) -> None:
        now = self.clock()
        self.counters["bytes"] += len(data)
        self.last_rx = now
        for ev in self.parser.feed(data):
            self._handle_event(ev, now)

    def _handle_event(self, ev: ParsedEvent, now: float) -> None:
        if ev.raw:
            self.last_line = ev.raw
        with self._lock:
            if ev.raw:
                self.raw_log.append({"t": now, "line": ev.raw})
        self.counters["lines"] += 1
        kind = ev.kind
        if kind == ParsedKind.DETECTION:
            self.counters["detections"] += 1
            self.last_detection = {"t": now, "rssi": ev.rssi, "mac": ev.mac, "child_id": ev.child_id, "station": ev.station_id}
        elif kind == ParsedKind.MALFORMED:
            self.counters["malformed"] += 1
        elif kind == ParsedKind.IGNORED:
            self.counters["ignored"] += 1
            if ev.reason and ev.reason.startswith("Firmware warning"):
                self.last_firmware_warning = {"t": now, "text": ev.reason}
        elif kind == ParsedKind.SCAN_STARTED:
            self.seen_in_scan.clear()
            self.counters["scans"] += 1
            with self._lock:
                self._scan_times.append(now)
        elif kind == ParsedKind.NOT_DETECTED:
            self.counters["not_detected"] += 1
        elif kind == ParsedKind.BOOT:
            self.seen_in_scan.clear()
            self.counters["boots"] += 1
        elif kind == ParsedKind.CHILD_BANNER:
            self.child_banner_seen = True

        if kind not in (ParsedKind.IGNORED, ParsedKind.SCAN_STARTED) or (ev.reason or "").startswith("Firmware warning"):
            with self._lock:
                self.parsed_log.append(
                    {"t": now, "kind": kind.value, "station": ev.station_id, "rssi": ev.rssi, "mac": ev.mac, "reason": ev.reason}
                )
        self.manager._on_parsed(self, ev, now)

    def should_submit_scan(self, now: float) -> bool:
        """Rate-limit scan heartbeats (a faulty board can print thousands per second)."""
        if now - self._last_scan_submit >= self.SCAN_SUBMIT_INTERVAL_S:
            self._last_scan_submit = now
            return True
        return False

    # ---------------------------------------------------------- reporting
    def diagnostics_hints(self, now: float) -> list[dict[str, str]]:
        hints: list[dict[str, str]] = []
        if self.conflict:
            hints.append({"level": "error", "text": self.conflict})
        if self.state == PortState.RETRYING and self.message:
            hints.append({"level": "error", "text": f"{self.message} {self.hint or ''}".strip()})
        if self.last_firmware_warning and now - self.last_firmware_warning["t"] < 120:
            hints.append({"level": "warning", "text": f"{self.last_firmware_warning['text']}. The board is recovering its BLE scanner."})
        if self.child_banner_seen:
            hints.append({"level": "warning", "text": "This port printed the CHILD transmitter banner. It is the transmitter, not a receiving station."})
        if self.is_connected and self.connected_since:
            quiet_since = self.last_rx or self.connected_since
            if now - quiet_since > self.SILENCE_WARNING_S:
                hints.append(
                    {
                        "level": "warning",
                        "text": "Connected but no data received. Check that the board runs the AMAN station sketch, "
                        "that the baud rate is 115200, and try 'Restart board'.",
                    }
                )
            p = self.parser
            if p.lines_total >= 5 and p.garbled_lines / max(1, p.lines_total) > 0.3:
                hints.append(
                    {"level": "warning", "text": "Received data is garbled - likely an incorrect baud rate (firmware uses 115200) or a board in a bad state. Try 'Restart board'."}
                )
            if self.scan_rate() > 4.0:
                hints.append(
                    {
                        "level": "warning",
                        "text": "Abnormal scan loop: the station restarts scans many times per second without results "
                        "(BLE scan failure). Press 'Restart board' to recover.",
                    }
                )
            if not self.identified_station and not self.expected_station and self.counters["lines"] > 0:
                hints.append(
                    {
                        "level": "info",
                        "text": "Station not identified yet. Identity is read from the boot banner or from the first detection. "
                        "Press 'Restart board' or set the expected station for this port.",
                    }
                )
            if self.identified_station and self.expected_station and self.identified_station != self.expected_station:
                hints.append(
                    {
                        "level": "warning",
                        "text": f"Port was assigned to {self.expected_station} but the firmware reports {self.identified_station}. "
                        "The firmware identity is used.",
                    }
                )
        return hints

    def snapshot(self, now: float, include_logs: bool = False) -> dict[str, Any]:
        message = self.message
        if self.state == PortState.CONNECTED and self.last_rx:
            silent_for = now - self.last_rx
            if silent_for > 8.0:
                message = f"Connected - no data for {silent_for:.0f} s"
            elif self.last_detection and now - self.last_detection["t"] < 10.0:
                message = "Receiving - beacon detected"
            else:
                message = "Receiving - scanning"
        data: dict[str, Any] = {
            "port": self.port,
            "state": self.state.value,
            "message": message,
            "hint": self.hint,
            "expected_station": self.expected_station,
            "identified_station": self.identified_station,
            "identified_via": self.identified_via,
            "effective_station": self.effective_station,
            "conflict": self.conflict,
            "connected_since": self.connected_since,
            "uptime_s": (now - self.connected_since) if self.connected_since else None,
            "last_rx": self.last_rx,
            "last_line": self.last_line,
            "last_detection": self.last_detection,
            "counters": dict(self.counters),
            "scan_rate_hz": round(self.scan_rate(), 2),
            "hints": self.diagnostics_hints(now),
        }
        if include_logs:
            with self._lock:
                data["raw_log"] = list(self.raw_log)
                data["parsed_log"] = list(self.parsed_log)
        return data


class SerialManager(StationDataSource):
    """Owns the port workers and maps ports to station identities."""

    mode = DataMode.HARDWARE

    def __init__(
        self,
        *,
        baud: int = 115200,
        serial_factory: SerialFactory = open_pyserial,
        identify_on_connect: bool = True,
        silence_timeout_s: float = 8.0,
        target_mac: str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.baud = baud
        self.serial_factory = serial_factory
        self.identify_on_connect = identify_on_connect
        self.silence_timeout_s = silence_timeout_s
        self.target_mac = target_mac.lower() if target_mac else None
        self.clock = clock
        self._workers: dict[str, PortWorker] = {}
        self._lock = threading.RLock()
        self._sink: ObservationSink | None = None
        self._pending: list[PortSelection] = []
        self.on_change: Callable[[], None] | None = None

    # -------------------------------------------------- StationDataSource
    def start(self, sink: ObservationSink) -> None:
        self._sink = sink
        if self._pending:
            self.select(self._pending)
            self._pending = []

    def stop(self) -> None:
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
        for w in workers:
            w.stop()
        for w in workers:
            w.join(timeout=2.0)
        self._sink = None

    def link_statuses(self) -> dict[str, LinkStatus]:
        now = self.clock()
        out: dict[str, LinkStatus] = {}
        with self._lock:
            workers = list(self._workers.values())
        for w in workers:
            station = w.effective_station
            if not station:
                continue
            if w.is_connected:
                quiet_since = w.last_rx or w.connected_since or now
                if now - quiet_since <= self.silence_timeout_s:
                    status = LinkStatus(station, LinkState.ONLINE, w.port, w.message, w.connected_since)
                else:
                    status = LinkStatus(station, LinkState.SILENT, w.port, "Connected but no data received", w.connected_since)
            elif w.state == PortState.RETRYING:
                status = LinkStatus(station, LinkState.ERROR, w.port, w.message)
            else:
                status = LinkStatus(station, LinkState.CONNECTING if w.state == PortState.CONNECTING else LinkState.OFFLINE, w.port, w.message)
            existing = out.get(station)
            if existing is None or (status.operational and not existing.operational):
                out[station] = status
        return out

    @property
    def has_receivers(self) -> bool:
        with self._lock:
            return bool(self._workers)

    # ----------------------------------------------------------- control
    def set_pending_selection(self, selections: list[PortSelection]) -> None:
        """Remember a selection to open when the source starts (saved ports)."""
        self._pending = list(selections)

    def selections(self) -> list[PortSelection]:
        with self._lock:
            return [PortSelection(w.port, w.expected_station) for w in self._workers.values()]

    @staticmethod
    def validate_selection(selections: list[PortSelection]) -> None:
        ports = [s.port.strip().upper() for s in selections]
        if len(ports) != len(set(ports)):
            raise ValueError("The same COM port was selected twice.")
        expected = [s.expected_station for s in selections if s.expected_station]
        if len(expected) != len(set(expected)):
            raise ValueError("Two ports cannot be assigned to the same station.")
        if any(not s.port.strip() for s in selections):
            raise ValueError("Empty port name.")

    def select(self, selections: list[PortSelection]) -> None:
        """Open exactly the selected ports (closing ports no longer selected)."""
        self.validate_selection(selections)
        if self._sink is None:
            self._pending = list(selections)
            return
        wanted = {s.port.strip(): s for s in selections}
        to_stop: list[PortWorker] = []
        with self._lock:
            for port, worker in list(self._workers.items()):
                if port not in wanted:
                    to_stop.append(self._workers.pop(port))
            for port, sel in wanted.items():
                worker = self._workers.get(port)
                if worker is not None:
                    worker.expected_station = sel.expected_station or None
                    continue
                worker = PortWorker(
                    port,
                    self,
                    expected_station=sel.expected_station or None,
                    baud=self.baud,
                    serial_factory=self.serial_factory,
                    identify_on_connect=self.identify_on_connect,
                    clock=self.clock,
                )
                self._workers[port] = worker
                worker.start()
        for w in to_stop:
            w.stop()
        for w in to_stop:
            w.join(timeout=2.0)
        self._recheck_conflicts()
        self._notify_change()

    def worker(self, port: str) -> PortWorker | None:
        with self._lock:
            return self._workers.get(port)

    def reconnect(self, port: str) -> bool:
        w = self.worker(port)
        if w:
            w.request_reconnect()
        return w is not None

    def reset_board(self, port: str) -> bool:
        w = self.worker(port)
        if w:
            w.request_reset()
        return w is not None

    def clear_logs(self, port: str | None = None) -> None:
        with self._lock:
            workers = [self._workers[port]] if port and port in self._workers else list(self._workers.values())
        for w in workers:
            w.clear_logs()

    def diagnostics(self, include_logs: bool = False) -> list[dict[str, Any]]:
        now = self.clock()
        with self._lock:
            workers = list(self._workers.values())
        return [w.snapshot(now, include_logs) for w in workers]

    def worker_for_station(self, station_id: str) -> PortWorker | None:
        with self._lock:
            for w in self._workers.values():
                if w.effective_station == station_id:
                    return w
        return None

    # ------------------------------------------------------ internal hooks
    def _notify_change(self) -> None:
        cb = self.on_change
        if cb:
            try:
                cb()
            except Exception:  # noqa: BLE001
                log.exception("on_change callback failed")

    def _claim(self, worker: PortWorker, station_id: str, via: str) -> None:
        """Assign a station identity to *worker*, preventing duplicates."""
        with self._lock:
            owner = next(
                (
                    w
                    for w in self._workers.values()
                    if w is not worker and w.identified_station == station_id and not w.conflict and w.is_connected
                ),
                None,
            )
            previous = worker.identified_station
            worker.identified_station = station_id
            worker.identified_via = via
            if owner is not None:
                msg = (
                    f"{worker.port} and {owner.port} both report {station_id}. Data from {worker.port} is ignored. "
                    f"Each station must run its own sketch (Station_A / Station_B): re-upload the correct sketch to one board."
                )
                if worker.conflict != msg:
                    log.warning(msg)
                worker.conflict = msg
            else:
                worker.conflict = None
            if previous != station_id or owner is not None:
                self._notify_change()

    def _recheck_conflicts(self) -> None:
        with self._lock:
            for w in self._workers.values():
                if w.conflict and w.identified_station:
                    self._claim(w, w.identified_station, w.identified_via or "recheck")

    def _on_parsed(self, worker: PortWorker, ev: ParsedEvent, now: float) -> None:
        if ev.kind in (ParsedKind.DETECTION, ParsedKind.BOOT, ParsedKind.HEARTBEAT) and ev.station_id:
            if ev.station_id != worker.identified_station or worker.conflict:
                self._claim(worker, ev.station_id, ev.kind.value)
        station = worker.effective_station
        sink = self._sink
        if station is None or sink is None:
            return
        if ev.kind == ParsedKind.DETECTION:
            if self.target_mac and ev.mac != self.target_mac:
                return
            key = ev.mac or ev.child_id or "?"
            if key in worker.seen_in_scan:
                worker.counters["duplicates"] += 1
                return
            worker.seen_in_scan.add(key)
            sink.submit(
                Observation(station, ObservationKind.DETECTION, DataMode.HARDWARE, now, ev.rssi, ev.mac, ev.child_id, worker.port)
            )
        elif ev.kind == ParsedKind.SCAN_STARTED:
            if worker.should_submit_scan(now):
                sink.submit(Observation(station, ObservationKind.SCAN_STARTED, DataMode.HARDWARE, now, port=worker.port))
        elif ev.kind == ParsedKind.NOT_DETECTED:
            sink.submit(Observation(station, ObservationKind.NOT_DETECTED, DataMode.HARDWARE, now, port=worker.port))
        elif ev.kind == ParsedKind.BOOT:
            sink.submit(Observation(station, ObservationKind.BOOT, DataMode.HARDWARE, now, port=worker.port))
        elif ev.kind == ParsedKind.HEARTBEAT:
            sink.submit(Observation(station, ObservationKind.HEARTBEAT, DataMode.HARDWARE, now, port=worker.port))
