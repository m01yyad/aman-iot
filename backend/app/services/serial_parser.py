"""Parser for the human-readable serial output of the AMAN station firmware.

The firmware (``firmware/Aman_Station_A/Aman_Station_A.ino``) is the source of
truth. A station prints, for every 2-second scan::

    Scanning for child...
    ==============================
    CHILD DETECTED
    Station: Station_A
    Child ID: AMAN_CHILD_001
    MAC: d4:e9:f4:b4:d8:96
    RSSI: -64 dBm
    ==============================

or ``Child NOT detected in this scan``. At boot it prints
``AMAN - Station A Starting`` after the ESP32 ROM boot messages.

Observed on real hardware (see ``tests/fixtures/station_a_boot_capture.log``):

* several detection blocks may follow each other within one scan, so a
  closing separator can be directly followed by an opening separator;
* the port may be opened in the middle of a block (partial message);
* the ROM bootloader prints its own lines, and line noise / a wrong baud
  rate produces undecodable bytes.

The parser is a pure, incremental state machine: feed it raw bytes in any
chunk size and it returns structured :class:`ParsedEvent` objects. It does no
I/O and keeps no clock, which makes it fully unit-testable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

RSSI_MIN_DBM = -120
RSSI_MAX_DBM = -1

_SEPARATOR = re.compile(r"^={5,}$")
_BOOT = re.compile(r"^AMAN\s*-\s*Station[\s_]+([A-Za-z0-9]+)\s+Starting\b", re.IGNORECASE)
_CHILD_BANNER = re.compile(r"^AMAN CHILD BEACON$|^BLE Broadcasting Started$", re.IGNORECASE)
_FIELD = re.compile(r"^(Station|Child ID|MAC|RSSI)\s*:\s*(.*)$", re.IGNORECASE)
_MAC = re.compile(r"^(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$")
_RSSI = re.compile(r"^(-?\d{1,4})\s*(?:dBm)?$", re.IGNORECASE)
_STATION_ID = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")
# Optional heartbeat emitted by the v2 firmware: "AMAN_HB station=Station_A seq=12 ..."
_HEARTBEAT = re.compile(r"^AMAN_HB\s+(.*)$")
# Optional warning emitted by the v2 firmware: "AMAN_WARN station=Station_A msg=scan_failing_reinit_ble"
_WARNING = re.compile(r"^AMAN_WARN\s+(.*)$")
# Lines printed by the ESP32 ROM bootloader / IDF that we silently ignore.
_BOOT_NOISE_PREFIXES = (
    "ets ",
    "rst:",
    "configsip:",
    "clk_drv:",
    "mode:",
    "load:",
    "entry ",
    "ho ",
    "E (",
    "W (",
    "I (",
    "Brownout",
    "Guru Meditation",
    "Backtrace",
    "Rebooting",
    "waiting for download",
)

SCAN_LINE = "Scanning for child..."
NOT_DETECTED_LINE = "Child NOT detected in this scan"
DETECTED_LINE = "CHILD DETECTED"


class ParsedKind(str, Enum):
    DETECTION = "detection"
    SCAN_STARTED = "scan_started"
    NOT_DETECTED = "not_detected"
    BOOT = "boot"
    HEARTBEAT = "heartbeat"
    CHILD_BANNER = "child_banner"  # this port is the transmitter, not a station
    MALFORMED = "malformed"
    IGNORED = "ignored"


@dataclass(slots=True)
class ParsedEvent:
    kind: ParsedKind
    raw: str = ""
    station_id: str | None = None
    child_id: str | None = None
    mac: str | None = None
    rssi: int | None = None
    reason: str | None = None
    extra: dict[str, str] = field(default_factory=dict)


def normalize_station_id(token: str) -> str:
    """'A' -> 'Station_A'; 'Station_A' stays as is."""
    token = token.strip()
    if token.lower().startswith("station_"):
        return "Station_" + token[8:]
    return f"Station_{token}"


def validate_rssi(text: str) -> tuple[int | None, str | None]:
    """Return (rssi, None) when valid, otherwise (None, reason)."""
    m = _RSSI.match(text.strip())
    if not m:
        return None, f"RSSI is not an integer dBm value: {text!r}"
    value = int(m.group(1))
    if not RSSI_MIN_DBM <= value <= RSSI_MAX_DBM:
        return None, f"RSSI {value} dBm outside valid range [{RSSI_MIN_DBM}, {RSSI_MAX_DBM}]"
    return value, None


class SerialLineParser:
    """Incremental parser for one serial port."""

    def __init__(self, max_line_length: int = 512) -> None:
        self.max_line_length = max_line_length
        self._buffer = bytearray()
        self._block: dict[str, str] | None = None
        self._block_lines: list[str] = []
        # Simple counters useful for diagnostics (e.g. wrong baud rate).
        self.lines_total = 0
        self.garbled_lines = 0

    # ------------------------------------------------------------------ bytes
    def feed(self, data: bytes) -> list[ParsedEvent]:
        """Feed raw bytes (any chunk size). Returns all complete events."""
        events: list[ParsedEvent] = []
        if not data:
            return events
        self._buffer.extend(data)
        while True:
            idx = self._buffer.find(b"\n")
            if idx < 0:
                break
            raw = bytes(self._buffer[:idx])
            del self._buffer[: idx + 1]
            events.extend(self.parse_line(self._decode(raw)))
        if len(self._buffer) > self.max_line_length:
            junk = self._decode(bytes(self._buffer[:80]))
            self._buffer.clear()
            self.garbled_lines += 1
            events.append(
                ParsedEvent(
                    ParsedKind.MALFORMED,
                    raw=junk,
                    reason="Line too long without newline (binary noise or wrong baud rate?)",
                )
            )
        return events

    def _decode(self, raw: bytes) -> str:
        text = raw.decode("utf-8", errors="replace").replace("\r", "")
        return text

    # ------------------------------------------------------------------ lines
    def parse_line(self, line: str) -> list[ParsedEvent]:
        line = line.strip().lstrip("\x00")
        if not line:
            return []
        self.lines_total += 1

        if self._is_garbled(line):
            self.garbled_lines += 1
            out = self._abort_block("garbled data inside detection block")
            out.append(
                ParsedEvent(ParsedKind.MALFORMED, raw=line[:120], reason="Undecodable characters (wrong baud rate or electrical noise?)")
            )
            return out

        if _SEPARATOR.match(line):
            if self._block is not None:
                return self._close_block(line)
            return []  # opening separator; the block starts with CHILD DETECTED

        if line == DETECTED_LINE:
            out = self._finish_open_block()
            self._block = {}
            self._block_lines = [line]
            return out

        field_match = _FIELD.match(line)
        if field_match:
            if self._block is None:
                return [
                    ParsedEvent(
                        ParsedKind.MALFORMED,
                        raw=line,
                        reason="Detection field outside a detection block (partial message, e.g. port opened mid-block)",
                    )
                ]
            key = field_match.group(1).lower()
            self._block[key] = field_match.group(2).strip()
            self._block_lines.append(line)
            return []

        # Any other recognised line terminates an open block first.
        if line.startswith(SCAN_LINE.rstrip(".")):
            out = self._finish_open_block()
            out.append(ParsedEvent(ParsedKind.SCAN_STARTED, raw=line))
            return out

        if line.startswith(NOT_DETECTED_LINE):
            out = self._finish_open_block()
            out.append(ParsedEvent(ParsedKind.NOT_DETECTED, raw=line))
            return out

        boot = _BOOT.match(line)
        if boot:
            out = self._abort_block("station rebooted during detection block")
            out.append(ParsedEvent(ParsedKind.BOOT, raw=line, station_id=normalize_station_id(boot.group(1))))
            return out

        hb = _HEARTBEAT.match(line)
        if hb:
            return self._finish_open_block() + [self._parse_heartbeat(line, hb.group(1))]

        warn = _WARNING.match(line)
        if warn:
            return self._finish_open_block() + [ParsedEvent(ParsedKind.IGNORED, raw=line, reason=f"Firmware warning: {warn.group(1)}")]

        if _CHILD_BANNER.match(line):
            return [ParsedEvent(ParsedKind.CHILD_BANNER, raw=line)]

        if line.startswith(_BOOT_NOISE_PREFIXES) or line.startswith("=") or line.startswith("Device:"):
            return [ParsedEvent(ParsedKind.IGNORED, raw=line)]

        return [ParsedEvent(ParsedKind.IGNORED, raw=line, reason="Unrecognised line")]

    # ------------------------------------------------------------- internals
    @staticmethod
    def _is_garbled(line: str) -> bool:
        bad = sum(1 for ch in line if ch == "�" or (ord(ch) < 32 and ch != "\t"))
        return bad > 0 and bad / len(line) > 0.1

    def _parse_heartbeat(self, line: str, body: str) -> ParsedEvent:
        pairs: dict[str, str] = {}
        for token in body.split():
            if "=" in token:
                k, v = token.split("=", 1)
                pairs[k.strip().lower()] = v.strip()
        station = pairs.get("station")
        if not station or not _STATION_ID.match(station):
            return ParsedEvent(ParsedKind.MALFORMED, raw=line, reason="Heartbeat without valid station id")
        return ParsedEvent(ParsedKind.HEARTBEAT, raw=line, station_id=normalize_station_id(station), extra=pairs)

    def _close_block(self, closing_line: str) -> list[ParsedEvent]:
        assert self._block is not None
        block, lines = self._block, self._block_lines
        self._block, self._block_lines = None, []
        return [self._build_detection(block, lines)]

    def _finish_open_block(self) -> list[ParsedEvent]:
        """A block was not closed by a separator (separator line lost)."""
        if self._block is None:
            return []
        block, lines = self._block, self._block_lines
        self._block, self._block_lines = None, []
        return [self._build_detection(block, lines)]

    def _abort_block(self, reason: str) -> list[ParsedEvent]:
        if self._block is None:
            return []
        raw = " | ".join(self._block_lines)
        self._block, self._block_lines = None, []
        return [ParsedEvent(ParsedKind.MALFORMED, raw=raw, reason=f"Incomplete detection block: {reason}")]

    def _build_detection(self, block: dict[str, str], lines: list[str]) -> ParsedEvent:
        raw = " | ".join(lines)
        missing = [k for k in ("station", "child id", "mac", "rssi") if not block.get(k)]
        if missing:
            return ParsedEvent(ParsedKind.MALFORMED, raw=raw, reason=f"Incomplete detection block, missing: {', '.join(missing)}")
        station = block["station"]
        if not _STATION_ID.match(station):
            return ParsedEvent(ParsedKind.MALFORMED, raw=raw, reason=f"Invalid station identifier {station!r}")
        mac = block["mac"]
        if not _MAC.match(mac):
            return ParsedEvent(ParsedKind.MALFORMED, raw=raw, reason=f"Invalid MAC address {mac!r}")
        rssi, err = validate_rssi(block["rssi"])
        if err:
            return ParsedEvent(ParsedKind.MALFORMED, raw=raw, reason=err)
        return ParsedEvent(
            ParsedKind.DETECTION,
            raw=raw,
            station_id=normalize_station_id(station),
            child_id=block["child id"],
            mac=mac.lower(),
            rssi=rssi,
        )
