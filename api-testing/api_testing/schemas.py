"""Public request and response models for the API testing control plane."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    """Reject undeclared fields at the control-plane boundary."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")


class EnvironmentName(StrEnum):
    """Supported profile names; URLs and credentials are operator settings."""

    LOCAL = "local"
    DEV = "dev"
    STAGING = "staging"


class TestSuite(StrEnum):
    """Allowlisted, read-only test suites."""

    HEALTH = "health"
    CONTRACT = "contract"
    CATALOG = "catalog"
    AUTHENTICATED = "authenticated"
    CATALOG_DETAIL = "catalog-detail"
    BOOKINGS = "bookings"
    PAYMENTS = "payments"
    SEARCH = "search"
    USER = "user"


class RunStatus(StrEnum):
    """Lifecycle states exposed for an accepted test run."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class CheckStatus(StrEnum):
    """Outcome for one predefined API check."""

    PASSED = "passed"
    FAILED = "failed"


class CreateRunRequest(StrictModel):
    """Select a configured environment and one or more known suites."""

    environment: EnvironmentName
    suites: Annotated[list[TestSuite], Field(min_length=1, max_length=10)]

    @field_validator("suites")
    @classmethod
    def suites_must_be_unique(cls, value: list[TestSuite]) -> list[TestSuite]:
        if len(value) != len(set(value)):
            raise ValueError("Suite selections must not contain duplicates.")
        return value


class CheckResult(StrictModel):
    """Sanitized check outcome; response bodies and credentials are not stored."""

    name: str
    status: CheckStatus
    message: str
    status_code: int | None = None
    duration_ms: Annotated[float, Field(ge=0)]


class RunResponse(StrictModel):
    """Test run status and sanitized results."""

    run_id: UUID = Field(default_factory=uuid4)
    environment: EnvironmentName
    suites: list[TestSuite]
    status: RunStatus
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
    results: list[CheckResult] = Field(default_factory=list)


class EnvironmentResponse(StrictModel):
    """Safe environment metadata, without target URL or credential values."""

    name: EnvironmentName
    authenticated_checks_available: bool


class HealthResponse(StrictModel):
    """Liveness response for the testing control plane."""

    status: str = "alive"
