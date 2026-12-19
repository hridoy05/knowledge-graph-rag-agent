from __future__ import annotations

from pathlib import Path

import pytest

from app.storage import LocalObjectStorage, R2ObjectStorage, create_storage
from tests.conftest import build_settings


def test_storage_factory_defaults_to_local(tmp_path: Path) -> None:
    settings = build_settings(storage_local_dir=str(tmp_path))

    storage = create_storage(settings)

    assert settings.storage_backend == "local"
    assert isinstance(storage, LocalObjectStorage)


def test_storage_factory_selects_r2_only_with_settings() -> None:
    settings = build_settings(
        storage_backend="r2",
        r2_account_id="account",
        r2_access_key_id="key",
        r2_secret_access_key="secret",
        r2_bucket="bucket",
    )

    storage = create_storage(settings)

    assert isinstance(storage, R2ObjectStorage)


def test_r2_settings_are_required_when_selected() -> None:
    with pytest.raises(ValueError) as excinfo:
        build_settings(storage_backend="r2")

    message = str(excinfo.value)
    assert "R2_ACCOUNT_ID" in message
    assert "R2_ACCESS_KEY_ID" in message
    assert "R2_SECRET_ACCESS_KEY" in message
    assert "R2_BUCKET" in message
