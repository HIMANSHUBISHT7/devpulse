"""Skill tracker + 'Start today's task' workflow + daily report."""

import asyncio
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Date, DateTime, ForeignKey, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app import audit, connectors, engine
from app.api import current_owner, stored_token
from app.connectors.base import ConnectorError, RateLimited
from app.db import Base, get_session
from app.models import Owner, PlatformProfile
from app.practice import PracticeSnapshot, summary

router = APIRouter()
# shortcut: guards one server process (how start.ps1 runs it); several workers would need a database lock
_start_lock = asyncio.Lock()


class Skill(Base):
    __tablename__ = "skills"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    level: Mapped[int] = mapped_column()  # self-rated 0-5
    evidence: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(20), default="manual")


class DailyTask(Base):
    __tablename__ = "daily_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(300))
    track: Mapped[str] = mapped_column(String(10))  # you | agent
    minutes: Mapped[int] = mapped_column(default=30)
    why: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="todo")  # todo | done
    completed_by: Mapped[str | None] = mapped_column(String(10))
    evidence: Mapped[str | None] = mapped_column(String(500))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("owners.id"))


class SkillIn(BaseModel):
    name: str = Field(max_length=80)
    level: int = Field(ge=0, le=5)
    evidence: str | None = Field(None, max_length=500)


class CompleteIn(BaseModel):
    completed_by: str = Field(pattern="^(you|agent)$")
    evidence: str = Field(min_length=3, max_length=500, description="link, commit, note: required")


def _t(t: DailyTask) -> dict:
    return {"id": t.id, "day": t.day.isoformat(), "title": t.title, "track": t.track,
            "minutes": t.minutes, "why": t.why, "status": t.status,
            "completed_by": t.completed_by, "evidence": t.evidence}


@router.put("/skills")
async def upsert_skill(body: SkillIn, owner: Owner = Depends(current_owner),
                       session: AsyncSession = Depends(get_session)):
    s = await session.scalar(select(Skill).where(Skill.name == body.name))
    if s is None:
        s = Skill(name=body.name, level=body.level, evidence=body.evidence)
        session.add(s)
    else:
        s.level, s.evidence = body.level, body.evidence
    await session.commit()
    await audit.record(session, owner.email, "skill.upsert", body.name, owner_id=owner.id)
    return {"name": s.name, "level": s.level, "source": "manual (self-rated)"}


@router.get("/skills/gaps")
async def gaps(_: Owner = Depends(current_owner), session: AsyncSession = Depends(get_session)):
    known = {s.name: s.level for s in (await session.scalars(select(Skill))).all()}
    return {"basis": "self-rated levels vs Full Stack + AI Engineer target list",
            "gaps": engine.skill_gaps(known)}


async def _github_quality(session: AsyncSession) -> list[dict]:
    """[] means "checked, nothing to fix" or "no GitHub profile declared". A failed check raises, so a
    GitHub outage or rate limit is never shown as a clean profile."""
    p = await session.scalar(select(PlatformProfile).where(PlatformProfile.platform == "github"))
    if p is None:
        return []
    conn = connectors.get_connector("github", await stored_token(session, "github"))
    try:
        return engine.profile_quality(await conn.summary(p.username))
    except RateLimited as e:
        raise HTTPException(429, f"GitHub rate limit reached, try again later ({e})") from e
    except ConnectorError as e:
        raise HTTPException(502, f"could not check GitHub: {e}") from e
    finally:
        await conn.aclose()


@router.get("/analytics/profile-quality")
async def profile_quality(_: Owner = Depends(current_owner),
                          session: AsyncSession = Depends(get_session)):
    return {"source": "GitHub public API (live)", "findings": await _github_quality(session)}


@router.post("/daily/start", status_code=201)
async def start_today(owner: Owner = Depends(current_owner),
                      session: AsyncSession = Depends(get_session)):
    """'Start today's task': builds today's plan from recorded data. Idempotent per day.
    If the GitHub check fails nothing is saved, so the plan is not frozen without its profile tasks."""
    today = date.today()
    async with _start_lock:  # a double click must not store two plans for one day
        existing = (await session.scalars(select(DailyTask).where(DailyTask.day == today))).all()
        if existing:
            return {"day": today.isoformat(), "created": False, "tasks": [_t(t) for t in existing]}
        practice = (await summary(owner, session))["platforms"]
        last = await session.scalar(
            select(PracticeSnapshot.taken_on).order_by(PracticeSnapshot.taken_on.desc()).limit(1))
        known = {s.name: s.level for s in (await session.scalars(select(Skill))).all()}
        plan = engine.build_plan(today, practice, await _github_quality(session),
                                 engine.skill_gaps(known), last)
        rows = [DailyTask(day=today, owner_id=owner.id, **t) for t in plan]
        session.add_all(rows)
        await session.commit()
    await audit.record(session, owner.email, "daily.start", today.isoformat(),
                       {"tasks": len(rows)}, owner_id=owner.id)
    return {"day": today.isoformat(), "created": True, "tasks": [_t(t) for t in rows]}


@router.post("/daily/tasks/{task_id}/complete")
async def complete(task_id: int, body: CompleteIn, owner: Owner = Depends(current_owner),
                   session: AsyncSession = Depends(get_session)):
    t = await session.get(DailyTask, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    if t.track == "you" and body.completed_by != "you":
        raise HTTPException(422, "this is a 'you' task: the agent cannot mark it complete")
    if t.status == "done":  # who did it and the evidence are a record, not a draft
        raise HTTPException(409, "this task is already done")
    t.status, t.completed_by, t.evidence = "done", body.completed_by, body.evidence
    t.completed_at = datetime.now(UTC)
    await session.commit()
    await audit.record(session, owner.email, "daily.complete", str(t.id),
                       {"by": body.completed_by}, owner_id=owner.id)
    return _t(t)


@router.get("/daily/report")
async def report(_: Owner = Depends(current_owner), session: AsyncSession = Depends(get_session)):
    rows = (await session.scalars(select(DailyTask).where(DailyTask.day == date.today()))).all()
    return {"day": date.today().isoformat(), **engine.daily_report([_t(t) for t in rows])}
