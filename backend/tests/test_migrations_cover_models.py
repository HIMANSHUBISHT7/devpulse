"""Guards against the bug where Alembic autogenerate silently produced empty migrations
because a model module was never imported by alembic/env.py."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
ENV = (Path(__file__).resolve().parent.parent / "alembic" / "env.py").read_text(encoding="utf8")


def test_every_model_module_is_imported_by_alembic_env():
    model_modules = [p.stem for p in APP.glob("*.py") if re.search(r"\(Base\)", p.read_text(encoding="utf8"))]
    assert model_modules, "expected at least one model module"
    for m in model_modules:
        assert re.search(rf"from app import [^\n]*\b{m}\b", ENV), f"alembic/env.py must import app.{m}"
