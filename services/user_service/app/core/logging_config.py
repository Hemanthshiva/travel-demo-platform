"""Safe baseline logging configuration for the User Service."""

import logging

from .config import get_settings


def configure_logging() -> None:
    """Configure logs without attaching request bodies or search criteria."""
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
