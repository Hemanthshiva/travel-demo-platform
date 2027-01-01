"""Minimal logging configuration for the Catalog Service."""

import logging

from .config import settings


def configure_logging() -> None:
    """Configure standard output logging without request secrets or payloads."""
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
