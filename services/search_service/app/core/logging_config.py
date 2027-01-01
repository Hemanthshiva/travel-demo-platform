"""Minimal Search Service logging configuration."""

import logging

from .config import settings


def configure_logging() -> None:
    """Log service operations without query payloads or credentials."""
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
