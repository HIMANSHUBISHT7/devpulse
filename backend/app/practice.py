"""DSA / coding practice tracker. All data here is MANUAL (self-reported snapshots);
it is labelled as such everywhere and never mixed with API-verified activity."""

from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Date, DateTime, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app import audit
from app.api import current_owner
from app.db import Base, get_session
from app.models import Owner

router = APIRouter(prefix="/practice")


class PracticeSnapshot(Base):
    __tablename__ = "practice_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(40))
    taken_on: Mapped[date] = mapped_column(Date)
    easy: Mapped[int] = mapped_column(default=0)
    medium: Mapped[int] = mapped_column(default=0)
    hard: Mapped[int] = mapped_column(default=0)
    other: Mapped[int] = mapped_column(default=0)  # platforms without difficulty split
    rating: Mapped[int | None] = mapped_column()
    evidence: Mapped[str | None] = mapped_column(String(500))  # URL or note (e.g. screenshot)
    source: Mapped[str] = mapped_column(String(20), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 default=lambda: datetime.now(UTC))

    @property
    def total(self) -> int:
        return self.easy + self.medium + self.hard + self.other


class SnapshotIn(BaseModel):
    platform: str = Field(max_length=40)
    taken_on: date
    easy: int = Field(0, ge=0, le=100_000)
    medium: int = Field(0, ge=0, le=100_000)
    hard: int = Field(0, ge=0, le=100_000)
    other: int = Field(0, ge=0, le=100_000)
    rating: int | None = Field(None, ge=-100_000, le=100_000)
    evidence: str | None = Field(None, max_length=500)

    @field_validator("taken_on")
    @classmethod
    def not_in_the_future(cls, v: date) -> date:
        # one day of slack: the browser's local date can be a day ahead of UTC
        if v > datetime.now(UTC).date() + timedelta(days=1):
            raise ValueError("taken_on is in the future")
        return v


def _out(s: PracticeSnapshot) -> dict:
    return {"id": s.id, "platform": s.platform, "taken_on": s.taken_on.isoformat(),
            "easy": s.easy, "medium": s.medium, "hard": s.hard, "other": s.other,
            "total": s.total, "rating": s.rating, "evidence": s.evidence, "source": s.source}


@router.post("/snapshots", status_code=201)
async def add_snapshot(body: SnapshotIn, owner: Owner = Depends(current_owner),
                       session: AsyncSession = Depends(get_session)):
    s = PracticeSnapshot(**{**body.model_dump(), "platform": body.platform.lower()})
    session.add(s)
    await session.commit()
    await audit.record(session, owner.email, "practice.snapshot", s.platform,
                       {"total": s.total, "source": "manual"}, owner_id=owner.id)
    return _out(s)


@router.get("/summary")
async def summary(_: Owner = Depends(current_owner), session: AsyncSession = Depends(get_session)):
    rows = (await session.scalars(
        select(PracticeSnapshot).order_by(PracticeSnapshot.taken_on, PracticeSnapshot.id))).all()
    by_platform: dict[str, list[PracticeSnapshot]] = {}
    for r in rows:
        by_platform.setdefault(r.platform, []).append(r)
    out = []
    for snaps in by_platform.values():
        latest = snaps[-1]
        # a corrected (lower) total is not negative progress
        delta = max(0, latest.total - snaps[-2].total) if len(snaps) > 1 else None
        out.append({**_out(latest), "snapshots": len(snaps), "solved_since_previous": delta,
                    "hard_share": round(latest.hard / latest.total, 3) if latest.total else 0})
    return {"source": "manual (self-reported)", "platforms": out,
            "grand_total": sum(p["total"] for p in out)}
