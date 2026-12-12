from typing import Literal

from pydantic import BaseModel


class DependencyChecks(BaseModel):
    database: Literal["ok", "error"]
    redis: Literal["ok", "error"]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    environment: str
    checks: DependencyChecks
