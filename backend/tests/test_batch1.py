import sqlite3

import pytest

from app import audit, config
from app.security import VaultError, decrypt_secret, encrypt_secret

PW = "correct-horse-battery"
CREDS = {"email": "me@example.com", "password": PW}


def auth(client):
    client.post("/auth/setup", json=CREDS)
    tok = client.post("/auth/login", json=CREDS).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_setup_only_once(client):
    assert client.post("/auth/setup", json=CREDS).status_code == 201
    assert client.post("/auth/setup", json=CREDS).status_code == 409


def test_login_rejects_wrong_password(client):
    client.post("/auth/setup", json=CREDS)
    r = client.post("/auth/login", json={**CREDS, "password": "wrong-password-xx"})
    assert r.status_code == 401


def test_protected_routes_need_token(client):
    assert client.get("/profiles").status_code == 401
    assert client.post("/credentials", json={}).status_code in (401, 422)


def test_new_profile_is_unverified(client):
    h = auth(client)
    r = client.post("/profiles", json={"platform": "GitHub", "username": "HIMANSHUBISHT7"}, headers=h)
    assert r.json()["status"] == "unverified"
    assert client.get("/profiles", headers=h).json()[0]["status"] == "unverified"


def test_credential_encrypted_at_rest_and_never_returned(client, tmp_path):
    h = auth(client)
    secret = "ghp_super_secret_value"
    r = client.post("/credentials", json={"platform": "github", "label": "ro", "secret": secret},
                    headers=h)
    assert r.status_code == 201 and secret not in r.text
    db = sqlite3.connect(str(tmp_path / "t.db"))
    raw = db.execute("select ciphertext from credentials").fetchone()[0]
    assert secret.encode() not in raw
    assert decrypt_secret(raw) == secret


def test_audit_logs_actions_without_secrets(client, tmp_path):
    h = auth(client)
    client.post("/credentials", json={"platform": "github", "label": "ro", "secret": "s3cr3t-value"},
                headers=h)
    db = sqlite3.connect(str(tmp_path / "t.db"))
    actions = [a for (a,) in db.execute("select action from audit_log")]
    assert "credential.add" in actions and "auth.login" in actions
    assert "s3cr3t-value" not in str(db.execute("select * from audit_log").fetchall())


def test_redact():
    assert audit.redact({"access_token": "abc", "scopes": "read"}) == {
        "access_token": "[REDACTED]", "scopes": "read"}


def test_vault_wrong_key_fails(client, monkeypatch):
    ct = encrypt_secret("hello")
    from cryptography.fernet import Fernet

    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    config.get_settings.cache_clear()
    with pytest.raises(VaultError):
        decrypt_secret(ct)


def test_duplicate_profile_is_409_not_500(client):
    h = auth(client)
    body = {"platform": "github", "username": "HIMANSHUBISHT7"}
    assert client.post("/profiles", json=body, headers=h).status_code == 201
    assert client.post("/profiles", json=body, headers=h).status_code == 409


def test_profile_username_cannot_alter_api_paths(client):
    h = auth(client)
    for bad in ("../admin", "a/b", "..", "x?y=1", ""):
        r = client.post("/profiles", json={"platform": "github", "username": bad}, headers=h)
        assert r.status_code == 422, bad
