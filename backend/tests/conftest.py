import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import api, config, db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    monkeypatch.setenv("APP_SECRET_KEY", "x" * 40)
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    config.get_settings.cache_clear()
    api._failed_logins.clear()
    from app.main import app

    with TestClient(app) as c:
        yield c
    config.get_settings.cache_clear()
    db._engine = None
    db._sessionmaker = None
