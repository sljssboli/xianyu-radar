from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.api import create_app  # noqa: E402
from app.config import AppSettings  # noqa: E402
from app.db import Database  # noqa: E402


@pytest.fixture
def data_dir(tmp_path):
    path = tmp_path / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture
def app_settings(data_dir):
    return AppSettings(data_dir=data_dir, static_dir=ROOT / "static", port=8000)


@pytest.fixture
def db(app_settings):
    database = Database(app_settings.data_dir / "xianyu_radar.db")
    database.init_schema()
    return database


@pytest.fixture
def app(app_settings, db):
    return create_app(app_settings, db=db, start_scheduler=False)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client
