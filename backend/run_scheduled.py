"""Foreground local server entry point for Windows Task Scheduler."""
from pathlib import Path
import logging
from logging.handlers import RotatingFileHandler
import sys
import uvicorn

if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    logs = root / "logs"
    logs.mkdir(exist_ok=True)
    handler = RotatingFileHandler(logs / "backend.log", maxBytes=5_000_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    # One direct foreground process (no reload subprocess); Scheduler owns it.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.info("Starting CyberMiyako backend (loopback only)")
    try:
        config = uvicorn.Config("main:app", host="127.0.0.1", port=8000,
                                log_config=None, reload=False)
        server = uvicorn.Server(config)
        server.run()
        if not server.started:
            sys.exit(1)
    except Exception:
        logging.exception("Backend startup failed")
        sys.exit(1)
