from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit, connectors
from app.connectors.base import ConnectorError, RateLimited
from app.db import get_session
from app.models import Credential, Owner, PlatformProfile
from app.security import (
    create_access_token,
    decode_access_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


class Creds(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12)


class ProfileIn(BaseModel):
    platform: str = Field(pattern=r"^[A-Za-z]{2,40}$")
    # goes into platform API URL paths, so no slashes and no leading dot
    username: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
    url: str | None = None


class CredentialIn(BaseModel):
    platform: str
    label: str
    scopes: str | None = None
    secret: str = Field(min_length=1)


async def current_owner(
    cred: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> Owner:
    sub = decode_access_token(cred.credentials) if cred else None
    owner = await session.get(Owner, int(sub)) if sub else None
    if owner is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or missing token")
    return owner


@router.post("/auth/setup", status_code=201)
async def setup(body: Creds, session: AsyncSession = Depends(get_session)):
    """One-time owner bootstrap. Refuses once an owner exists."""
    if (await session.scalar(select(func.count()).select_from(Owner))) > 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "owner already configured")
    owner = Owner(email=body.email, password_hash=hash_password(body.password))
    session.add(owner)
    await session.commit()
    await audit.record(session, "system", "owner.setup", owner_id=owner.id)
    return {"id": owner.id}


@router.post("/auth/login")
async def login(body: Creds, session: AsyncSession = Depends(get_session)):
    owner = await session.scalar(select(Owner).where(Owner.email == body.email))
    if owner is None or not verify_password(body.password, owner.password_hash):
        await audit.record(session, body.email, "auth.login_failed")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
    await audit.record(session, body.email, "auth.login", owner_id=owner.id)
    return {"access_token": create_access_token(str(owner.id)), "token_type": "bearer"}


@router.get("/profiles")
async def list_profiles(
    _: Owner = Depends(current_owner), session: AsyncSession = Depends(get_session)
):
    rows = (await session.scalars(select(PlatformProfile))).all()
    return [
        {"id": p.id, "platform": p.platform, "username": p.username, "url": p.url,
         "source": p.source, "status": p.status}
        for p in rows
    ]


@router.post("/profiles", status_code=201)
async def add_profile(
    body: ProfileIn,
    owner: Owner = Depends(current_owner),
    session: AsyncSession = Depends(get_session),
):
    """Declares a profile. Status stays 'unverified' until a connector verifies it."""
    p = PlatformProfile(platform=body.platform.lower(), username=body.username, url=body.url)
    session.add(p)
    await session.commit()
    await audit.record(session, owner.email, "profile.add", f"{p.platform}:{p.username}",
                       owner_id=owner.id)
    return {"id": p.id, "status": p.status}


@router.post("/profiles/{profile_id}/verify")
async def verify_profile(
    profile_id: int,
    owner: Owner = Depends(current_owner),
    session: AsyncSession = Depends(get_session),
):
    """Runs a live read-only check. Only a successful check marks the profile 'connected'."""
    p = await session.get(PlatformProfile, profile_id)
    if p is None:
        raise HTTPException(404, "profile not found")
    if p.platform in connectors.MANUAL_ONLY:
        raise HTTPException(422, f"{p.platform} has no supported API: use manual import")
    cred = await session.scalar(select(Credential).where(Credential.platform == p.platform))
    token = decrypt_secret(cred.ciphertext) if cred else None
    conn = connectors.get_connector(p.platform, token)
    if conn is None:
        raise HTTPException(422, f"no connector for {p.platform} yet")
    try:
        res = await conn.verify(p.username)
    except RateLimited as e:
        raise HTTPException(429, str(e)) from e
    except ConnectorError as e:
        raise HTTPException(502, f"platform check failed: {e}") from e
    finally:
        await conn.aclose()
    if res.ok:
        p.status, p.source, p.last_verified_at = "connected", "api", res.checked_at
    else:
        p.status = "failed"
    await session.commit()
    await audit.record(session, owner.email, "profile.verify", f"{p.platform}:{p.username}",
                       {"ok": res.ok, "detail": res.detail}, owner_id=owner.id)
    return {"id": p.id, "status": p.status, "detail": res.detail}


@router.post("/credentials", status_code=201)
async def add_credential(
    body: CredentialIn,
    owner: Owner = Depends(current_owner),
    session: AsyncSession = Depends(get_session),
):
    """Stores an encrypted token. The secret is never returned by any endpoint."""
    c = Credential(platform=body.platform.lower(), label=body.label, scopes=body.scopes,
                   ciphertext=encrypt_secret(body.secret))
    session.add(c)
    await session.commit()
    await audit.record(session, owner.email, "credential.add", f"{c.platform}:{c.label}",
                       {"scopes": body.scopes}, owner_id=owner.id)
    return {"id": c.id, "platform": c.platform, "label": c.label, "scopes": c.scopes}
