"""Domain types shared by every station data source.

A *data source* (USB serial today, simulation for development, possibly MQTT
in the future) turns whatever the stations send into a stream of
:class:`Observation` objects plus :class:`LinkStatus` reports. Everything
downstream (localization, alerts, persistence, WebSocket) only ever sees these
types, so the localization pipeline does not know or care where the data
came from.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol


class DataMode(str, Enum):
    """Operating mode. Data produced in one mode is never mixed with the other."""

    HARDWARE = "hardware"
    SIMULATION = "simulation"


class ObservationKind(str, Enum):
    DETECTION = "detection"  # the station saw the transmitter (has RSSI)
    SCAN_STARTED = "scan_started"  # "Scanning for child..."
    NOT_DETECTED = "not_detected"  # "Child NOT detected in this scan"
    BOOT = "boot"  # "AMAN - Station A Starting"
    HEARTBEAT = "heartbeat"  # optional v2 firmware heartbeat


@dataclass(frozen=True, slots=True)
class Observation:
    """One fact reported by one receiving station."""

    station_id: str
    kind: ObservationKind
    mode: DataMode
    timestamp: float = field(default_factory=time.time)  # unix epoch seconds
    rssi: int | None = None
    mac: str | None = None
    child_id: str | None = None
    port: str | None = None


class LinkState(str, Enum):
    """Health of the transport between a station and the backend."""

    OFFLINE = "offline"  # not connected / not selected / unplugged
    CONNECTING = "connecting"
    ONLINE = "online"  # connected and producing data
    SILENT = "silent"  # connected but no data for a while
    ERROR = "error"


@dataclass(slots=True)
class LinkStatus:
    station_id: str
    state: LinkState
    port: str | None = None
    message: str | None = None
    since: float | None = None

    @property
    def operational(self) -> bool:
        return self.state == LinkState.ONLINE


class ObservationSink(Protocol):
    """Thread-safe receiver of observations (implemented by the tracking service)."""

    def submit(self, observation: Observation) -> None: ...


class StationDataSource(ABC):
    """Abstract source of station observations.

    Implementations: :class:`~app.services.serial_manager.SerialManager`
    (real hardware) and :class:`~app.services.simulation.SimulationDataSource`.
    A future ``MqttDataSource`` would implement the same interface.
    """

    mode: DataMode

    @abstractmethod
    def start(self, sink: ObservationSink) -> None:
        """Begin delivering observations to *sink*."""

    @abstractmethod
    def stop(self) -> None:
        """Stop and release all resources (ports, threads, tasks)."""

    @abstractmethod
    def link_statuses(self) -> dict[str, LinkStatus]:
        """Current link status per known station id."""

    @property
    def has_receivers(self) -> bool:
        """True when at least one receiver is configured/selected."""
        return bool(self.link_statuses())
