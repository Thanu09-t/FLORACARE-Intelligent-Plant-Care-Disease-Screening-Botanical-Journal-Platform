"""Typed health-check response schema."""

from pydantic import BaseModel


class DatabaseStatus(BaseModel):
    dialect: str
    connected: bool
    persistent: bool = True


class SchedulerStatus(BaseModel):
    enabled: bool
    running: bool
    backend: str


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    database: DatabaseStatus
    scheduler: SchedulerStatus
