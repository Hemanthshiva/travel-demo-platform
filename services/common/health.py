"""Health endpoint factory shared by the service scaffolds."""

from fastapi import FastAPI


def create_app(service_name: str) -> FastAPI:
    """Create a health-only application for a named service."""
    app = FastAPI(title=service_name)

    @app.get("/health/live", tags=["health"])
    def liveness() -> dict[str, str]:
        return {"status": "alive", "service": service_name}

    @app.get("/health/ready", tags=["health"])
    def readiness() -> dict[str, str]:
        return {"status": "ready", "service": service_name}

    return app
