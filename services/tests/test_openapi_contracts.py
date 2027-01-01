"""Validate each service's published schema and the composed Gateway contract."""

import json
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from openapi_spec_validator import validate

from services.export_openapi import SERVICE_APPS, build_openapi_document

CONTRACT_BASELINE = (
    Path(__file__).resolve().parents[2] / "contracts/openapi/travel-app.json"
)


@pytest.mark.parametrize(("service", "application"), SERVICE_APPS)
def test_service_openapi_schema_is_valid(service: str, application: FastAPI) -> None:
    schema = application.openapi()

    validate(schema)

    assert schema["info"]["title"] == f"{service}-service"
    assert schema["paths"]


def test_consolidated_gateway_openapi_schema_is_valid() -> None:
    schema = build_openapi_document()

    validate(schema)

    info = cast(dict[str, object], schema["info"])
    paths = cast(dict[str, object], schema["paths"])
    assert info["title"] == "Travel App API"
    assert "/api/v1/chat" in paths


def test_checked_in_contract_baseline_matches_service_schemas() -> None:
    baseline = json.loads(CONTRACT_BASELINE.read_text(encoding="utf-8"))
    current = build_openapi_document()

    assert baseline == current


def test_chat_operation_exposes_typed_request_and_response_contract() -> None:
    schema = build_openapi_document()
    paths = cast(dict[str, object], schema["paths"])
    chat_path = cast(dict[str, object], paths["/api/v1/chat"])
    chat_operation = cast(dict[str, object], chat_path["post"])
    components_section = cast(dict[str, object], schema["components"])
    components = cast(dict[str, object], components_section["schemas"])

    request_body = cast(dict[str, object], chat_operation["requestBody"])
    request_content = cast(dict[str, object], request_body["content"])
    request_json = cast(dict[str, object], request_content["application/json"])
    request_schema = cast(dict[str, object], request_json["schema"])
    responses = cast(dict[str, object], chat_operation["responses"])
    response_200 = cast(dict[str, object], responses["200"])
    response_content = cast(dict[str, object], response_200["content"])
    response_json = cast(dict[str, object], response_content["application/json"])
    response_schema = cast(dict[str, object], response_json["schema"])

    assert chat_operation["security"]
    assert request_schema["$ref"] == "#/components/schemas/booking_ChatRequest"
    assert response_schema["$ref"] == "#/components/schemas/booking_ChatResponse"
    chat_request = cast(dict[str, object], components["booking_ChatRequest"])
    assert chat_request["required"] == ["message"]
    properties = cast(dict[str, object], chat_request["properties"])
    message = cast(dict[str, object], properties["message"])
    assert message["minLength"] == 1
    assert message["maxLength"] == 500
    chat_response = cast(dict[str, object], components["booking_ChatResponse"])
    assert chat_response["required"] == ["reply"]
    assert "bookings" not in chat_response["required"]
