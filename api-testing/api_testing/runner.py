"""Bounded asynchronous orchestration for predefined API test suites."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID

from .checks import run_suite
from .config import EnvironmentProfile, Settings
from .schemas import (
    CheckResult,
    CheckStatus,
    CreateRunRequest,
    RunResponse,
    RunStatus,
    TestSuite,
)

SuiteRunner = Callable[
    [TestSuite, EnvironmentProfile, float], Awaitable[list[CheckResult]]
]


class RunCapacityExceeded(Exception):
    """Raised when all permitted background run slots are occupied."""


class EnvironmentNotConfigured(Exception):
    """Raised when a requested named environment has no configured target."""


class CredentialsNotConfigured(Exception):
    """Raised when authenticated checks have no operator-configured token."""


class RunManager:
    """Keep bounded in-process job state and execute known suites."""

    def __init__(
        self,
        settings: Settings,
        suite_runner: SuiteRunner = run_suite,
    ) -> None:
        self._settings = settings
        self._suite_runner = suite_runner
        self._runs: dict[UUID, RunResponse] = {}
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._lock = asyncio.Lock()

    async def submit(self, request: CreateRunRequest) -> RunResponse:
        """Create an asynchronous run or reject it when target/capacity is invalid."""
        profiles = self._settings.environments()
        profile = profiles.get(request.environment)
        if profile is None:
            raise EnvironmentNotConfigured from None
        authenticated_suites = {
            TestSuite.AUTHENTICATED,
            TestSuite.BOOKINGS,
            TestSuite.PAYMENTS,
            TestSuite.USER,
        }
        if (
            any(suite in authenticated_suites for suite in request.suites)
            and profile.bearer_token is None
        ):
            raise CredentialsNotConfigured from None

        async with self._lock:
            self._prune_finished_runs()
            if (
                len(self._tasks) >= self._settings.max_concurrent_runs
                or len(self._runs) >= self._settings.max_stored_runs
            ):
                raise RunCapacityExceeded from None

            now = datetime.now(UTC)
            run = RunResponse(
                environment=request.environment,
                suites=request.suites,
                status=RunStatus.QUEUED,
                created_at=now,
                updated_at=now,
            )
            self._runs[run.run_id] = run
            task = asyncio.create_task(self._execute(run.run_id, profile))
            self._tasks[run.run_id] = task
            return run

    async def get(self, run_id: UUID) -> RunResponse | None:
        """Return a stored run status, if it is still within retention."""
        async with self._lock:
            return self._runs.get(run_id)

    async def close(self) -> None:
        """Cancel active test runs during application shutdown."""
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _execute(self, run_id: UUID, profile: EnvironmentProfile) -> None:
        run = self._runs[run_id]
        results: list[CheckResult] = []
        self._runs[run_id] = run.model_copy(
            update={"status": RunStatus.RUNNING, "updated_at": datetime.now(UTC)}
        )
        try:
            for suite in run.suites:
                try:
                    suite_results = await self._suite_runner(
                        suite, profile, self._settings.request_timeout_seconds
                    )
                except Exception as exc:
                    results.append(
                        CheckResult(
                            name=f"{suite.value}-suite",
                            status=CheckStatus.FAILED,
                            message=f"Suite execution failed ({type(exc).__name__}).",
                            duration_ms=0,
                        )
                    )
                else:
                    results.extend(suite_results)

            completed_at = datetime.now(UTC)
            status = (
                RunStatus.COMPLETED
                if results
                and all(result.status is CheckStatus.PASSED for result in results)
                else RunStatus.FAILED
            )
            self._runs[run_id] = self._runs[run_id].model_copy(
                update={
                    "status": status,
                    "updated_at": completed_at,
                    "completed_at": completed_at,
                    "results": results,
                }
            )
        finally:
            async with self._lock:
                self._tasks.pop(run_id, None)

    def _prune_finished_runs(self) -> None:
        while len(self._runs) >= self._settings.max_stored_runs:
            completed_id = next(
                (
                    run_id
                    for run_id, run in self._runs.items()
                    if run.status in {RunStatus.COMPLETED, RunStatus.FAILED}
                    and run_id not in self._tasks
                ),
                None,
            )
            if completed_id is None:
                break
            del self._runs[completed_id]
