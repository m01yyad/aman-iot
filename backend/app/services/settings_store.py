"""Persistence of operator-tunable runtime settings."""

from __future__ import annotations

import threading
import time
from typing import Any

from ..config import SETTINGS_UPGRADE_RESET, SETTINGS_VERSION, RuntimeSettings
from ..database import Database
from ..models import AppSetting

_KEY = "runtime"


class SettingsStore:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._lock = threading.Lock()
        self._settings = self._load()

    def _load(self) -> RuntimeSettings:
        with self.db.session() as s:
            row = s.get(AppSetting, _KEY)
            if row is None:
                return RuntimeSettings()
            try:
                # Unknown/removed keys are ignored; invalid values fall back to defaults.
                data = {k: v for k, v in row.value.items() if k in RuntimeSettings.model_fields}
                stored_version = int(data.get("settings_version", 1))
                for version, keys in SETTINGS_UPGRADE_RESET.items():
                    if stored_version < version:
                        for k in keys:
                            data.pop(k, None)  # take the new default
                data["settings_version"] = SETTINGS_VERSION
                settings = RuntimeSettings(**data)
            except Exception:  # noqa: BLE001
                return RuntimeSettings()
        if stored_version < SETTINGS_VERSION:
            self._save(settings)
        return settings

    def get(self) -> RuntimeSettings:
        return self._settings

    def update(self, patch: dict[str, Any]) -> RuntimeSettings:
        with self._lock:
            merged = self._settings.model_dump()
            merged.update({k: v for k, v in patch.items() if k in RuntimeSettings.model_fields})
            new = RuntimeSettings(**merged)  # raises ValidationError when invalid
            self._save(new)
            self._settings = new
            return new

    def reset(self, keep: tuple[str, ...] = ("selected_ports", "operating_mode")) -> RuntimeSettings:
        current = self._settings.model_dump()
        return self.update({**RuntimeSettings().model_dump(), **{k: current[k] for k in keep}})

    def _save(self, settings: RuntimeSettings) -> None:
        with self.db.session() as s:
            row = s.get(AppSetting, _KEY)
            if row is None:
                s.add(AppSetting(key=_KEY, value=settings.model_dump(), updated_at=time.time()))
            else:
                row.value = settings.model_dump()
                row.updated_at = time.time()
