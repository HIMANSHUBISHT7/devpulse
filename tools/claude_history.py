"""Counts Claude Code activity from local session logs without keeping any message text.

    python tools/claude_history.py [--logs DIR] [--detail]

Only counts and dates are kept, per project folder. Default output is totals, safe to quote
publicly. --detail adds one line per project folder (folder names can reveal company projects,
so keep that private).
"""

import argparse
import re
from datetime import datetime
from pathlib import Path

TYPE = re.compile(rb'"type":"(user|assistant)"')
HUMAN = re.compile(rb'"message":\{"role":"user","content":(?:"|\[\{"type":"text")')  # not a tool result
STAMP = re.compile(rb'"timestamp":"([0-9T:.\-]+Z?)"')


def local_day(raw: bytes):
    return datetime.fromisoformat(raw.decode().replace("Z", "+00:00")).astimezone().date()


def summarise(logs: Path) -> dict:
    projects: dict[str, dict] = {}
    for session in sorted(logs.glob("*/*.jsonl")):
        blank = {"sessions": 0, "prompts": 0, "replies": 0, "days": set()}
        p = projects.setdefault(session.parent.name, blank)
        p["sessions"] += 1
        with session.open("rb") as handle:
            for line in handle:
                head = line[:700]
                kind = TYPE.search(head)  # the first match is the line's own type, before the message body
                if not kind:
                    continue
                if kind[1] == b"user":
                    if not HUMAN.search(head):
                        continue
                    p["prompts"] += 1
                else:
                    p["replies"] += 1
                stamp = STAMP.search(line[-700:])
                if stamp:
                    p["days"].add(local_day(stamp[1]))
    active = {k: v for k, v in projects.items() if v["prompts"]}
    all_days = set().union(*(v["days"] for v in active.values())) if active else set()
    return {
        "projects": active,
        "totals": {
            "sessions": sum(v["sessions"] for v in active.values()),
            "projects": len(active),
            "prompts": sum(v["prompts"] for v in active.values()),
            "active_days": len(all_days),
            "first_day": min(all_days).isoformat() if all_days else None,
            "last_day": max(all_days).isoformat() if all_days else None,
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--logs", type=Path, default=Path.home() / ".claude" / "projects")
    ap.add_argument("--detail", action="store_true")
    args = ap.parse_args(argv)
    result = summarise(args.logs)
    print("totals:", result["totals"])
    if args.detail:
        for name, p in sorted(result["projects"].items(), key=lambda kv: -kv[1]["prompts"]):
            print(f"  {p['prompts']:5} prompts {p['sessions']:3} sessions {len(p['days']):3} days  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
