"""Certification tracker, learning log and the weekly report.

Rules: nothing is reported without a source record; certifications can only be 'earned' with a
proof URL; learning items can only be completed with notes (evidence of actual study)."""

from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy import Date, DateTime, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app import audit
from app.api import current_owner
from app.daily import DailyTask
from app.db import Base, get_session
from app.models import Owner
from app.practice import PracticeSnapshot

router = APIRouter()


class Certification(Base):
    __tablename__ = "certifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    issuer: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="planned")  # planned|in_progress|earned
    credential_url: Mapped[str | None] = mapped_column(String(500))
    earned_on: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20), default="manual")


class LearningItem(Base):
    __tablename__ = "learning_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(String(500))
    minutes: Mapped[int] = mapped_column(default=30)
    status: Mapped[str] = mapped_column(String(10), default="todo")  # todo|done
    notes: Mapped[str | None] = mapped_column(String(2000))
    completed_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 default=lambda: datetime.now(UTC))


class CertIn(BaseModel):
    name: str = Field(max_length=200)
    issuer: str = Field(max_length=120)


class CertStatusIn(BaseModel):
    status: str = Field(pattern="^(planned|in_progress|earned)$")
    credential_url: HttpUrl | None = None
    earned_on: date | None = None

    @field_validator("credential_url")
    @classmethod
    def fits_the_column(cls, v: HttpUrl | None) -> HttpUrl | None:
        if v and len(str(v)) > 500:  # the stored form, after escaping
            raise ValueError("credential_url is longer than 500 characters")
        return v


class LearnIn(BaseModel):
    title: str = Field(max_length=300)
    url: str | None = Field(None, max_length=500)
    minutes: int = Field(30, ge=5, le=600)


class LearnDoneIn(BaseModel):
    notes: str = Field(min_length=20, max_length=2000, description="what you learned, in your own words")


def weekly_report(week_end: date, tasks: list[dict], snapshots: list[dict],
                  learning: list[dict], certs: list[dict]) -> dict:
    start = week_end - timedelta(days=6)

    def inwin(d: date) -> bool:
        return start <= d <= week_end

    done = [t for t in tasks if t["status"] == "done" and inwin(t["day"])]
    planned = [t for t in tasks if inwin(t["day"])]
    by_plat: dict[str, list[dict]] = {}
    for s in sorted(snapshots, key=lambda s: (s["taken_on"], s["id"])):
        by_plat.setdefault(s["platform"], []).append(s)
    practice = []
    for plat, snaps in by_plat.items():
        before = [s for s in snaps if s["taken_on"] < start]
        inside = [s for s in snaps if inwin(s["taken_on"])]
        if not inside:
            continue
        base = before[-1] if before else (inside[0] if len(inside) > 1 else None)
        practice.append({
            "platform": plat, "latest_total": inside[-1]["total"],
            # a corrected (lower) total is not negative progress
            "solved_this_week": max(0, inside[-1]["total"] - base["total"]) if base else None,
            "cites": [f"snapshot#{s['id']}" for s in inside], "source": "manual (self-reported)"})
    learned = [x for x in learning if x["status"] == "done" and x["completed_on"]
               and inwin(x["completed_on"])]
    earned = [c for c in certs if c["status"] == "earned" and c["earned_on"]
              and inwin(c["earned_on"]) and c["credential_url"]]
    return {
        "week": f"{start.isoformat()} to {week_end.isoformat()}",
        "tasks": {
            "planned": len(planned), "completed": len(done),
            "you": [{"title": t["title"], "cite": f"task#{t['id']}"}
                    for t in done if t["completed_by"] == "you"],
            "agent": [{"title": t["title"], "cite": f"task#{t['id']}"}
                      for t in done if t["completed_by"] == "agent"],
        },
        "practice": practice,
        "learning": {"minutes": sum(x["minutes"] for x in learned),
                     "items": [{"title": x["title"], "cite": f"learning#{x['id']}"} for x in learned]},
        "certifications_earned": [{"name": c["name"], "issuer": c["issuer"],
                                   "proof": c["credential_url"], "cite": f"cert#{c['id']}"}
                                  for c in earned],
        "notes": ["Every line cites a stored record; unrecorded work is not counted.",
                  "Practice numbers are self-reported snapshots."],
    }


@router.post("/certifications", status_code=201)
async def add_cert(body: CertIn, owner: Owner = Depends(current_owner),
                   session: AsyncSession = Depends(get_session)):
    c = Certification(name=body.name, issuer=body.issuer)
    session.add(c)
    await session.commit()
    await audit.record(session, owner.email, "cert.add", c.name, owner_id=owner.id)
    return {"id": c.id, "status": c.status}


@router.put("/certifications/{cert_id}")
async def set_cert_status(cert_id: int, body: CertStatusIn, owner: Owner = Depends(current_owner),
                          session: AsyncSession = Depends(get_session)):
    c = await session.get(Certification, cert_id)
    if c is None:
        raise HTTPException(404, "certification not found")
    if body.status == "earned" and not (body.credential_url and body.earned_on):
        raise HTTPException(422, "'earned' needs credential_url (proof) and earned_on")
    c.status = body.status
    c.credential_url = str(body.credential_url) if body.credential_url else c.credential_url
    c.earned_on = body.earned_on or c.earned_on
    await session.commit()
    await audit.record(session, owner.email, "cert.status", f"{c.id}:{c.status}", owner_id=owner.id)
    return {"id": c.id, "status": c.status, "credential_url": c.credential_url}


@router.get("/certifications")
async def list_certs(_: Owner = Depends(current_owner), session: AsyncSession = Depends(get_session)):
    rows = (await session.scalars(select(Certification))).all()
    return [{"id": c.id, "name": c.name, "issuer": c.issuer, "status": c.status,
             "credential_url": c.credential_url,
             "verified": False} for c in rows]  # proof link is self-supplied, never auto-verified


@router.post("/learning", status_code=201)
async def add_learning(body: LearnIn, owner: Owner = Depends(current_owner),
                       session: AsyncSession = Depends(get_session)):
    x = LearningItem(**body.model_dump())
    session.add(x)
    await session.commit()
    await audit.record(session, owner.email, "learning.add", x.title, owner_id=owner.id)
    return {"id": x.id, "status": x.status}


@router.get("/learning")
async def list_learning(_: Owner = Depends(current_owner),
                        session: AsyncSession = Depends(get_session)):
    rows = (await session.scalars(select(LearningItem).order_by(LearningItem.id))).all()
    return [{"id": x.id, "title": x.title, "minutes": x.minutes, "status": x.status,
             "notes": x.notes} for x in rows]


@router.post("/learning/{item_id}/complete")
async def complete_learning(item_id: int, body: LearnDoneIn, owner: Owner = Depends(current_owner),
                            session: AsyncSession = Depends(get_session)):
    x = await session.get(LearningItem, item_id)
    if x is None:
        raise HTTPException(404, "learning item not found")
    if x.status == "done":
        raise HTTPException(409, "this learning item is already done")
    x.status, x.notes, x.completed_on = "done", body.notes, date.today()
    await session.commit()
    await audit.record(session, owner.email, "learning.complete", str(x.id), owner_id=owner.id)
    return {"id": x.id, "status": x.status, "completed_on": x.completed_on.isoformat()}


@router.get("/reports/weekly")
async def weekly(week_end: date | None = None, _: Owner = Depends(current_owner),
                 session: AsyncSession = Depends(get_session)):
    end = week_end or date.today()
    tasks = [{"id": t.id, "day": t.day, "title": t.title, "status": t.status,
              "completed_by": t.completed_by}
             for t in (await session.scalars(select(DailyTask))).all()]
    snaps = [{"id": s.id, "platform": s.platform, "taken_on": s.taken_on, "total": s.total}
             for s in (await session.scalars(select(PracticeSnapshot))).all()]
    learning = [{"id": x.id, "title": x.title, "status": x.status, "minutes": x.minutes,
                 "completed_on": x.completed_on}
                for x in (await session.scalars(select(LearningItem))).all()]
    certs = [{"id": c.id, "name": c.name, "issuer": c.issuer, "status": c.status,
              "credential_url": c.credential_url, "earned_on": c.earned_on}
             for c in (await session.scalars(select(Certification))).all()]
    return weekly_report(end, tasks, snaps, learning, certs)
