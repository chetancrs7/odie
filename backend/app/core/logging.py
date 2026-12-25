"""Logging setup for the API."""

import logging
import sys

from app.core.context import get_analysis_id, get_request_id

FORMAT = "%(asctime)s %(levelname)s %(name)s %(request_id)s %(analysis_id)s %(message)s"
NOISY_LOGGERS = ("httpx", "httpcore")

_handler: logging.Handler | None = None


class ContextFilter(logging.Filter):
    """Adds the IDs of the current request and analysis to each record, or a dash."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        record.analysis_id = get_analysis_id() or "-"
        return True


def configure_logging(level: str) -> None:
    """Send logs to stdout. Can be called more than once."""
    global _handler
    root = logging.getLogger()
    root.setLevel(level)
    if _handler is None:
        _handler = logging.StreamHandler(sys.stdout)
        _handler.setFormatter(logging.Formatter(FORMAT))
        _handler.addFilter(ContextFilter())
        root.addHandler(_handler)
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
