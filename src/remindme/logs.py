"""Log file and the last-resort exception hook. Reminder titles are never logged (PRD 12.1)."""

import logging
import os
import sys
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

logger = logging.getLogger(__name__)


def setup_logging(data_dir: Path) -> None:
    """Write problems to `logs\\remindme.log`; normal use writes nothing.

    The files can never exceed 256 KB in total. Set REMINDME_DEBUG=1 to record everything.
    """
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_dir / "remindme.log", maxBytes=128 * 1024, backupCount=1, encoding="utf-8", delay=True
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("remindme")
    root.setLevel(logging.DEBUG if os.environ.get("REMINDME_DEBUG") else logging.WARNING)
    root.addHandler(handler)


def install_exception_hook(notify: Callable[[], None]) -> None:
    """Log unhandled exceptions and call `notify` for the first one; the app keeps running."""
    notified = False

    def hook(kind, value, traceback) -> None:
        nonlocal notified
        logger.critical("unhandled exception", exc_info=(kind, value, traceback))
        if not notified:
            notified = True
            notify()

    sys.excepthook = hook
