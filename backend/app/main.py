"""AMAN backend entry point.

Run locally:  python -m app            (from the backend/ folder)
         or:  uvicorn app.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import APP_VERSION, AppConfig
from .database import Database
from .deps import Container
from .routers import evaluation, faces, hardware, history, registry, reports, settings, simulation, stations, system
from .services.serial_manager import SerialFactory, open_pyserial
from .services.settings_store import SettingsStore
from .services.tracking_service import TrackingService
from .websocket.manager import Broadcaster

log = logging.getLogger("aman")


def create_app(config: AppConfig | None = None, *, serial_factory: SerialFactory = open_pyserial, serve_frontend: bool = True) -> FastAPI:
    config = config or AppConfig.from_env()
    logging.basicConfig(level=config.log_level, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(config.db_path)
        db.create_all()
        store = SettingsStore(db)
        broadcaster = Broadcaster()
        tracking = TrackingService(db, store, broadcaster, serial_factory=serial_factory)
        app.state.container = Container(config, db, store, broadcaster, tracking)
        await tracking.start()
        log.info("AMAN %s ready on http://%s:%d (database: %s)", APP_VERSION, config.host, config.port, config.db_path)
        try:
            yield
        finally:
            await tracking.stop()
            db.engine.dispose()

    app = FastAPI(title="AMAN | أمان - Child Localization API", version=APP_VERSION, lifespan=lifespan,
                  description="Local API for the AMAN BLE child localization prototype.")

    for r in (system, hardware, stations, registry, faces, reports, history, settings, simulation, evaluation):
        app.include_router(r.router)

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        container: Container = ws.app.state.container
        await container.broadcaster.connect(ws)
        try:
            t = container.tracking
            await container.broadcaster.send(ws, t.state_message())
            await container.broadcaster.send(ws, {"type": "activity_snapshot", "events": list(t.activity)[:50]})
            while True:
                # Clients only send keep-alive pings; state flows server -> client.
                msg = await ws.receive_text()
                if msg == "ping":
                    await ws.send_text('{"type":"pong"}')
        except WebSocketDisconnect:
            pass
        finally:
            await container.broadcaster.disconnect(ws)

    if serve_frontend:
        _mount_frontend(app, config.frontend_dist)
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.is_file():
        @app.get("/", include_in_schema=False)
        def no_frontend() -> JSONResponse:
            return JSONResponse(
                {"message": "AMAN API is running, but the dashboard has not been built yet.",
                 "fix": "Run setup.bat (or: cd frontend && npm install && npm run build), then restart.",
                 "api_docs": "/docs"},
                status_code=503,
            )
        return

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> FileResponse:
        if full_path.startswith(("api/", "ws")):
            return JSONResponse({"detail": "Not Found"}, status_code=404)  # type: ignore[return-value]
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
