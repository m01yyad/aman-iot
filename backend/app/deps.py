"""Dependency container and FastAPI dependency helpers."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from .config import AppConfig
from .database import Database
from .services.settings_store import SettingsStore
from .services.tracking_service import TrackingService
from .websocket.manager import Broadcaster


@dataclass
class Container:
    config: AppConfig
    db: Database
    settings: SettingsStore
    broadcaster: Broadcaster
    tracking: TrackingService


def get_container(request: Request) -> Container:
    return request.app.state.container
