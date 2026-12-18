"""`python -m app` starts the AMAN server on localhost.

Options:
  --init-db   create and seed the database, then exit (used by setup.bat)
"""

from __future__ import annotations

import socket
import sys

from .config import AppConfig


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def main() -> int:
    cfg = AppConfig.from_env()
    if "--init-db" in sys.argv:
        from .database import Database

        cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
        db = Database(str(cfg.db_path))
        db.create_all()
        db.seed()
        print(f"Database ready: {cfg.db_path}")
        return 0

    if not _port_free(cfg.host, cfg.port):
        print(
            f"\n  Port {cfg.port} is already in use. AMAN may already be running - open http://{cfg.host}:{cfg.port}\n"
            f"  Otherwise close the other program, or set AMAN_PORT in .env to a different port.\n",
            file=sys.stderr,
        )
        return 2

    import uvicorn

    print(f"\n  AMAN is running at http://{cfg.host}:{cfg.port}  (press Ctrl+C to stop)\n")
    uvicorn.run("app.main:app", host=cfg.host, port=cfg.port, log_level=cfg.log_level.lower(), ws_ping_interval=20)
    return 0


if __name__ == "__main__":
    sys.exit(main())
