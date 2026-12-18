from __future__ import annotations

import sys
import threading
import time
from collections import deque
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FIXTURES = Path(__file__).parent / "fixtures"


def detection_block(station: str = "Station_A", rssi: int | str = -64, mac: str = "d4:e9:f4:b4:d8:96") -> bytes:
    return (
        "Scanning for child...\r\n"
        "==============================\r\n"
        "CHILD DETECTED\r\n"
        f"Station: {station}\r\n"
        "Child ID: AMAN_CHILD_001\r\n"
        f"MAC: {mac}\r\n"
        f"RSSI: {rssi} dBm\r\n"
        "==============================\r\n"
    ).encode()


NOT_DETECTED = b"Scanning for child...\r\nChild NOT detected in this scan\r\n"


class FakeSerial:
    """Scripted stand-in for serial.Serial (no hardware needed)."""

    def __init__(self, chunks: list[bytes] | None = None, *, repeat: bytes | None = None, interval: float = 0.02) -> None:
        self.chunks: deque[bytes] = deque(chunks or [])
        self.repeat = repeat
        self.interval = interval
        self.dtr = False
        self.rts = False
        self.closed = False
        self.unplugged = False
        self.reset_pulses = 0
        self._last_rts = False

    @property
    def in_waiting(self) -> int:
        if self.unplugged:
            from serial import SerialException

            raise SerialException("ClearCommError failed (PermissionError(13, 'The device does not recognize the command.', None, 22))")
        return len(self.chunks[0]) if self.chunks else 0

    def __setattr__(self, key, value):  # count RTS reset pulses
        if key == "rts" and getattr(self, "_last_rts", False) and value is False:
            object.__setattr__(self, "reset_pulses", self.reset_pulses + 1)
        if key == "rts":
            object.__setattr__(self, "_last_rts", value)
        object.__setattr__(self, key, value)

    def read(self, size: int = 1) -> bytes:
        if self.unplugged:
            from serial import SerialException

            raise SerialException("ReadFile failed (device disconnected)")
        if self.chunks:
            return self.chunks.popleft()
        time.sleep(self.interval)
        if self.repeat is not None:
            return self.repeat
        return b""

    def reset_input_buffer(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class ListSink:
    def __init__(self) -> None:
        self.items = []
        self._lock = threading.Lock()

    def submit(self, obs) -> None:
        with self._lock:
            self.items.append(obs)

    def of_kind(self, kind):
        with self._lock:
            return [o for o in self.items if o.kind == kind]


def wait_until(predicate, timeout: float = 5.0, interval: float = 0.02) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES
