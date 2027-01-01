"""Export the consolidated gateway OpenAPI document from service applications."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from services.api_gateway.app.main import app as gateway_app
from services.api_gateway.app.main import merge_openapi_schemas
from services.auth_service.app.main import app as auth_app
from services.booking_service.app.main import app as booking_app
from services.catalog_service.app.main import app as catalog_app
from services.payment_service.app.main import app as payment_app
from services.search_service.app.main import app as search_app
from services.user_service.app.main import app as user_app

SERVICE_APPS = (
    ("auth", auth_app),
    ("catalog", catalog_app),
    ("search", search_app),
    ("user", user_app),
    ("booking", booking_app),
    ("payment", payment_app),
)


def build_openapi_document() -> dict[str, object]:
    """Build the same consolidated OpenAPI schema served by API Gateway."""
    service_schemas = [
        (service, application.openapi()) for service, application in SERVICE_APPS
    ]
    return merge_openapi_schemas(gateway_app.openapi(), service_schemas)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Path where the consolidated OpenAPI JSON document will be written.",
    )
    arguments = parser.parse_args()

    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(
        json.dumps(build_openapi_document(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
