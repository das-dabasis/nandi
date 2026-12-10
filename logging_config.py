"""Logging configuration for the standalone genie assistant."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .config import ApplicationPaths


def configure_logging(paths: ApplicationPaths) -> logging.Logger:
    """Configure a dedicated logger for the standalone assistant."""
    logger = logging.getLogger("genie_assistant")
    if getattr(logger, "_genie_assistant_configured", False):
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        paths.log_path,
        maxBytes=1_500_000,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger._genie_assistant_configured = True  # type: ignore[attr-defined]
    return logger
