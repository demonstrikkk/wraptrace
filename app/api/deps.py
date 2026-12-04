"""FastAPI dependencies for application services."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.config.settings import Settings
from app.orchestration import OrchestratorRegistry
from app.services import CatalogService, ProfileService, RunService


def get_settings_from_app(request: Request) -> Settings:
    return request.app.state.settings


def get_run_service(request: Request) -> RunService:
    return request.app.state.run_service


def get_catalog_service(request: Request) -> CatalogService:
    return request.app.state.catalog_service


def get_profile_service(request: Request) -> ProfileService:
    return request.app.state.profile_service


def get_orchestrators(request: Request) -> OrchestratorRegistry:
    return request.app.state.orchestrators


SettingsDep = Annotated[Settings, Depends(get_settings_from_app)]
RunServiceDep = Annotated[RunService, Depends(get_run_service)]
CatalogServiceDep = Annotated[CatalogService, Depends(get_catalog_service)]
ProfileServiceDep = Annotated[ProfileService, Depends(get_profile_service)]
OrchestratorRegistryDep = Annotated[OrchestratorRegistry, Depends(get_orchestrators)]


__all__ = [
    "CatalogServiceDep",
    "OrchestratorRegistryDep",
    "ProfileServiceDep",
    "RunServiceDep",
    "SettingsDep",
    "get_catalog_service",
    "get_orchestrators",
    "get_profile_service",
    "get_run_service",
    "get_settings_from_app",
]
