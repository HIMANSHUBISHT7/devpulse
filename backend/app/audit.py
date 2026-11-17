from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog

_SENSITIVE = ("token", "secret", "password", "key", "authorization")


def redact(detail: dict | None) -> dict | None:
    if detail is None:
        return None
    return {
        k: "[REDACTED]" if any(s in k.lower() for s in _SENSITIVE) else v
        for k, v in detail.items()
    }


async def record(
    session: AsyncSession,
    actor: str,
    action: str,
    target: str | None = None,
    detail: dict | None = None,
    owner_id: int | None = None,
) -> None:
    session.add(
        AuditLog(actor=actor, action=action, target=target, detail=redact(detail), owner_id=owner_id)
    )
    await session.commit()
