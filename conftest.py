"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config.providers import LayerMode, ProviderModes
from app.config.settings import Settings


@pytest.fixture()
def fixture_modes() -> ProviderModes:
    return ProviderModes(sie=LayerMode.FIXTURE, llm=LayerMode.FIXTURE, tools=LayerMode.FIXTURE)


@pytest.fixture()
def live_modes() -> ProviderModes:
    return ProviderModes(sie=LayerMode.LIVE, llm=LayerMode.LIVE, tools=LayerMode.LIVE)


@pytest.fixture()
def settings_factory(tmp_path: Path):
    """Build Settings without reading the developer's .env or OS environment."""

    def _build(**overrides):
        base = dict(
            _env_file=None,
            sie_api_key="sk-sie-dummy-local",
            frontier_api_key="sk-dummy-local",
            frontier_model="claude-sonnet-4-5",
            warptrace_tools="fixture",
            repository_root=tmp_path / "repo",
            artifact_root=tmp_path / "artifacts",
            fixture_root=tmp_path / "fixtures",
            db_path=tmp_path / "artifacts" / "test.sqlite3",
            plan_approval_required=False,
        )
        base.update(overrides)
        return Settings(**base)

    return _build
