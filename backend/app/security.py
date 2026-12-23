"""Credential vault (Fernet), password hashing (argon2) and JWT helpers."""

from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

_hasher = PasswordHasher()


class VaultError(Exception):
    pass


def _fernet() -> Fernet:
    key = get_settings().credential_encryption_key
    if not key:
        raise VaultError("CREDENTIAL_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(key.encode())
    except ValueError as e:
        raise VaultError("CREDENTIAL_ENCRYPTION_KEY is not a valid Fernet key") from e


def encrypt_secret(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode())


def decrypt_secret(ciphertext: bytes) -> str:
    try:
        return _fernet().decrypt(ciphertext).decode()
    except InvalidToken as e:
        raise VaultError("cannot decrypt credential (wrong key or corrupt data)") from e


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except VerifyMismatchError:
        return False


def create_access_token(subject: str) -> str:
    s = get_settings()
    if len(s.app_secret_key) < 32:
        raise RuntimeError("APP_SECRET_KEY must be at least 32 characters")
    exp = datetime.now(UTC) + timedelta(minutes=s.access_token_minutes)
    return jwt.encode({"sub": subject, "exp": exp}, s.app_secret_key, algorithm="HS256")


def decode_access_token(token: str) -> str | None:
    try:
        data = jwt.decode(token, get_settings().app_secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return data.get("sub")
