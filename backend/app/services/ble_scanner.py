"""The laptop's own Bluetooth adapter as an extra receiving station.

The ESP32 stations scan for ~2 s, then report at most one detection per scan.
This source does the same with the computer's Bluetooth (via ``bleak``):
it listens continuously, groups advertisements into windows of
``window_s`` seconds and emits, per window, ``SCAN_STARTED`` and then either
one ``DETECTION`` (median RSSI of the window) or ``NOT_DETECTED``. The rest of
the pipeline cannot tell it apart from a serial station, and its data is
tagged as hardware data because it is a real radio measurement.

Only advertisements from the child beacon are used: matched by its BLE name
or service UUID, or by ``target_mac`` when one is configured. Nothing else is
recorded.
"""

from __future__ import annotations

import asyncio
import logging
import statistics
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

from .observations import DataMode, LinkState, LinkStatus, Observation, ObservationKind, ObservationSink

log = logging.getLogger("aman.ble")

LAPTOP_STATION_ID = "Station_C"
LAPTOP_PORT_LABEL = "Laptop Bluetooth"
CHILD_SERVICE_UUID = "12345678-1234-1234-1234-123456789abc"  # firmware/Aman_Child
RETRY_DELAY_S = 5.0


class Scanner(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...


AdvCallback = Callable[[str, str | None, list[str], int], None]  # address, name, service uuids, rssi
ScannerFactory = Callable[[AdvCallback], Scanner]


def bleak_scanner_factory(callback: AdvCallback) -> Scanner:
    """Real scanner using bleak (imported lazily so tests never need it)."""
    from bleak import BleakScanner

    def on_adv(device: Any, adv: Any) -> None:
        callback(device.address, adv.local_name, list(adv.service_uuids or []), int(adv.rssi))

    return BleakScanner(detection_callback=on_adv)


def matches_child(address: str, name: str | None, uuids: list[str], *, child_name: str, target_mac: str | None) -> bool:
    if target_mac:
        return address.lower() == target_mac.lower()
    if name and name == child_name:
        return True
    return CHILD_SERVICE_UUID in (u.lower() for u in uuids)


@dataclass
class ScanWindow:
    """Advertisements from the child collected during one scan window."""

    started: float
    rssi: list[int] = field(default_factory=list)
    address: str | None = None

    def add(self, address: str, rssi: int) -> None:
        self.rssi.append(rssi)
        self.address = address

    def result(self) -> int | None:
        return int(round(statistics.median(self.rssi))) if self.rssi else None


class LaptopBleScanner:
    """Runs a bleak scanner in its own thread and event loop."""

    mode = DataMode.HARDWARE

    def __init__(
        self,
        *,
        station_id: str = LAPTOP_STATION_ID,
        window_s: float = 2.5,
        child_name: str = "AMAN_CHILD_001",
        target_mac: str | None = None,
        scanner_factory: ScannerFactory = bleak_scanner_factory,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.station_id = station_id
        self.window_s = window_s
        self.child_name = child_name
        self.target_mac = target_mac
        self.scanner_factory = scanner_factory
        self.clock = clock
        self._sleep = sleep
        self.on_change: Callable[[], None] | None = None
        self._sink: ObservationSink | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._window: ScanWindow | None = None
        self.state = LinkState.OFFLINE
        self.message = "Laptop Bluetooth scanner is off"
        self.since: float | None = None
        self.windows = 0
        self.detections = 0
        self.advertisements = 0
        self.last_rssi: int | None = None
        self.last_detection: float | None = None
        self.last_address: str | None = None

    # ---------------------------------------------------------- lifecycle
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, sink: ObservationSink) -> None:
        if self.running:
            return
        self._sink = sink
        self._stop.clear()
        self._set_state(LinkState.CONNECTING, "Starting laptop Bluetooth scan")
        self._thread = threading.Thread(target=self._thread_main, name="aman-ble", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=8.0)
        self._thread = None
        self._sink = None
        self._set_state(LinkState.OFFLINE, "Laptop Bluetooth scanner is off")

    def link_statuses(self) -> dict[str, LinkStatus]:
        if not self.running:
            return {}
        return {self.station_id: LinkStatus(self.station_id, self.state, LAPTOP_PORT_LABEL, self.message, self.since)}

    def status(self) -> dict[str, Any]:
        return {
            "station_id": self.station_id,
            "running": self.running,
            "state": self.state.value,
            "message": self.message,
            "window_s": self.window_s,
            "windows": self.windows,
            "detections": self.detections,
            "advertisements": self.advertisements,
            "last_rssi": self.last_rssi,
            "last_detection": self.last_detection,
            "last_address": self.last_address,
        }

    # ------------------------------------------------------------ internals
    def _set_state(self, state: LinkState, message: str) -> None:
        changed = state != self.state or message != self.message
        if state != self.state:
            self.since = self.clock()
        self.state, self.message = state, message
        if changed and self.on_change:
            try:
                self.on_change()
            except Exception:  # noqa: BLE001
                pass

    def _emit(self, kind: ObservationKind, rssi: int | None = None, mac: str | None = None) -> None:
        sink = self._sink
        if sink is None:
            return
        sink.submit(
            Observation(
                self.station_id,
                kind,
                DataMode.HARDWARE,
                self.clock(),
                rssi=rssi,
                mac=mac.lower() if mac else None,
                child_id=self.child_name if kind == ObservationKind.DETECTION else None,
                port=LAPTOP_PORT_LABEL,
            )
        )

    def on_advertisement(self, address: str, name: str | None, uuids: list[str], rssi: int) -> None:
        """Scanner callback (any thread)."""
        if not matches_child(address, name, uuids, child_name=self.child_name, target_mac=self.target_mac):
            return
        if rssi >= 0 or rssi <= -127:  # -127 and 0 mean "no RSSI available" on some stacks
            return
        with self._lock:
            self.advertisements += 1
            if self._window is not None:
                self._window.add(address, rssi)

    def open_window(self) -> None:
        with self._lock:
            self._window = ScanWindow(self.clock())
        self._emit(ObservationKind.SCAN_STARTED)

    def close_window(self) -> int | None:
        with self._lock:
            window, self._window = self._window, None
        if window is None:
            return None
        self.windows += 1
        rssi = window.result()
        if rssi is None:
            self._emit(ObservationKind.NOT_DETECTED)
            return None
        self.detections += 1
        self.last_rssi = rssi
        self.last_detection = self.clock()
        self.last_address = window.address
        self._emit(ObservationKind.DETECTION, rssi=rssi, mac=window.address)
        return rssi

    def _thread_main(self) -> None:
        try:
            asyncio.run(self._run())
        except Exception:  # noqa: BLE001
            log.exception("Laptop Bluetooth scanner thread crashed")
            self._set_state(LinkState.ERROR, "Laptop Bluetooth scanner stopped unexpectedly")

    async def _wait(self, seconds: float) -> None:
        end = self.clock() + seconds
        while not self._stop.is_set() and self.clock() < end:
            await self._sleep(min(0.1, max(end - self.clock(), 0.0)))

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                scanner = self.scanner_factory(self.on_advertisement)
            except ImportError:
                self._set_state(LinkState.ERROR, "Python package 'bleak' is not installed: run setup.bat again")
                await self._wait(RETRY_DELAY_S)
                continue
            try:
                await scanner.start()
            except Exception as exc:  # noqa: BLE001
                self._set_state(LinkState.ERROR, f"Laptop Bluetooth unavailable ({exc}). Turn Bluetooth on in Windows settings.")
                await self._wait(RETRY_DELAY_S)
                continue
            self._set_state(LinkState.ONLINE, "Scanning with laptop Bluetooth")
            try:
                while not self._stop.is_set():
                    self.open_window()
                    await self._wait(self.window_s)
                    if self._stop.is_set():
                        break
                    self.close_window()
            finally:
                with self._lock:
                    self._window = None
                try:
                    await scanner.stop()
                except Exception:  # noqa: BLE001
                    log.debug("Error while stopping the BLE scanner", exc_info=True)
