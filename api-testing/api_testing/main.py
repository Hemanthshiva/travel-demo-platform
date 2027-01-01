"""FastAPI application for controlled API test execution."""

from __future__ import annotations

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status

from .checks import run_suite
from .config import Settings, get_settings
from .runner import (
    CredentialsNotConfigured,
    EnvironmentNotConfigured,
    RunCapacityExceeded,
    RunManager,
    SuiteRunner,
)
from .schemas import (
    CreateRunRequest,
    EnvironmentResponse,
    HealthResponse,
    RunResponse,
)


def create_app(
    settings: Settings | None = None,
    *,
    suite_runner: SuiteRunner | None = None,
) -> FastAPI:
    """Create a control API with injected settings for isolated testing."""
    config = settings or get_settings()
    manager = RunManager(config, suite_runner=suite_runner or run_suite)

    @asynccontextmanager
    async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
        yield
        await manager.close()

    application = FastAPI(
        title="API Testing Control Plane",
        version="1.0.0",
        description=(
            "Run allowlisted, read-only HTTP checks against configured environments."
        ),
        lifespan=lifespan,
    )
    application.state.run_manager = manager
    application.state.settings = config

    def require_runner_token(
        token: Annotated[str | None, Header(alias="X-API-Testing-Token")] = None,
    ) -> None:
        expected = config.runner_api_token
        if expected is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="API testing runner token is not configured.",
            )
        supplied = token or ""
        if not hmac.compare_digest(supplied, expected.get_secret_value()):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="A valid API testing runner token is required.",
            )

    @application.get("/health/live", response_model=HealthResponse, tags=["health"])
    async def liveness() -> HealthResponse:
        return HealthResponse()

    @application.get(
        "/api/v1/environments",
        response_model=list[EnvironmentResponse],
        dependencies=[Depends(require_runner_token)],
        tags=["runs"],
    )
    async def list_environments() -> list[EnvironmentResponse]:
        return [
            EnvironmentResponse(
                name=profile.name,
                authenticated_checks_available=profile.bearer_token is not None,
            )
            for profile in config.environments().values()
        ]

    @application.post(
        "/api/v1/runs",
        response_model=RunResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(require_runner_token)],
        tags=["runs"],
    )
    async def create_run(
        payload: CreateRunRequest,
        request: Request,
    ) -> RunResponse:
        run_manager: RunManager = request.app.state.run_manager
        try:
            return await run_manager.submit(payload)
        except EnvironmentNotConfigured:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The selected environment has no configured base URL.",
            ) from None
        except CredentialsNotConfigured:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Authenticated checks require an environment bearer token "
                    "configured by the operator."
                ),
            ) from None
        except RunCapacityExceeded:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="The API testing runner is at its concurrent run limit.",
                headers={"Retry-After": "5"},
            ) from None

    @application.get(
        "/api/v1/runs/{run_id}",
        response_model=RunResponse,
        dependencies=[Depends(require_runner_token)],
        tags=["runs"],
    )
    async def get_run(run_id: UUID, request: Request) -> RunResponse:
        run_manager: RunManager = request.app.state.run_manager
        run = await run_manager.get(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Test run was not found.")
        return run

    return application


app = create_app()
