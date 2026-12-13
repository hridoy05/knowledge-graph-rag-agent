from __future__ import annotations

import pytest
from pydantic import ValidationError

from tests.conftest import build_settings


def test_missing_required_variable_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_HOST", raising=False)

    with pytest.raises(ValidationError) as excinfo:
        build_settings(postgres_host=None)  # type: ignore[arg-type]

    assert "postgres_host" in str(excinfo.value)


def test_example_configuration_builds_database_url() -> None:
    settings = build_settings()

    assert settings.database_url == "postgresql://kgrag:kgrag@localhost:5433/kgrag"
    assert settings.cors_origin_list == ["http://localhost:3000"]


def test_cors_origins_split_on_commas() -> None:
    settings = build_settings(cors_origins="http://localhost:3000, http://localhost:3001")

    assert settings.cors_origin_list == [
        "http://localhost:3000",
        "http://localhost:3001",
    ]
