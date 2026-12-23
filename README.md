# DevPulse AI

A personal engineering-activity tracker that reports only what it can verify.

Developer profiles are scattered across GitHub, GitLab, coding sites and learning platforms, and
dashboards tend to flatter. DevPulse reads the platforms that have real APIs, records the rest as
clearly labelled manual data, and builds a daily plan and a weekly report in which every line points
at a stored record.

## What it does
- **Read-only connectors** for GitHub, GitLab, Hugging Face, Docker Hub and Stack Overflow. A profile
  shows as *connected* only after a live check succeeds. Connectors have no write methods (a test
  enforces this).
- **Manual import** for sites without a usable API (LeetCode, CodeChef, GeeksforGeeks, LinkedIn).
  Those numbers are stored and shown as self-reported. Nothing is scraped.
- **Daily plan** ("Start today's task"): rule-based, and each task says why it was chosen. Tasks are
  split into *you* and *agent*; the agent cannot complete your tasks, and completing any task needs
  evidence.
- **Weekly report** where every line cites its source record (`task#3`, `snapshot#2`).
- **Trackers** for practice counts, skills (self-rated, compared with a target list), learning notes
  and certifications (an "earned" certificate needs a proof link).
- **Security basics:** passwords hashed with argon2, signed tokens, platform tokens encrypted with
  Fernet, and an audit log that redacts secrets.
- **Tools:** `tools/portfolio_export.py` checks a folder for keys, personal details and company names
  before you share it; `tools/claude_history.py` counts Claude Code activity from local logs without
  keeping any message text.

## Stack
FastAPI, SQLAlchemy and Alembic on PostgreSQL; a Next.js 16 dashboard with Tailwind and shadcn/ui;
pytest, a Playwright browser test and GitHub Actions.

## Run it
```bash
cp .env.example .env     # set POSTGRES_PASSWORD, and use the same value inside DATABASE_URL
docker compose up -d     # PostgreSQL
cd backend
uv sync
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"   # -> APP_SECRET_KEY
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # -> CREDENTIAL_ENCRYPTION_KEY
uv run alembic upgrade head
uv run uvicorn app.main:app --port 8001
# in a second terminal
cd frontend && npm ci && NEXT_PUBLIC_API_URL=http://localhost:8001 npm run dev -- -p 3001
```
Open http://localhost:3001 and choose **First-time setup**. On Windows, `start.ps1` does all of this
after the `.env` is filled in.

## Tests
```bash
cd backend && uv run pytest                      # API, connectors, migrations
cd backend && uv run pytest ../tools             # the two tools
uv run --no-project --with playwright==1.65.2 python e2e/dashboard.py   # browser test, needs free ports 8001 and 3001
```

## Status and limits
- The planner is rule-based. There is no AI layer yet.
- Single owner account, for local use only: first-time setup is open to whoever reaches the port first, and the
  login limit is kept in memory for one server process.
- The dashboard is minimal.

Built with an AI assistant (Claude Code); commits carry a co-author line where it contributed.
