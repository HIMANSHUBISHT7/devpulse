"""Safe-export checker for company projects.

    python tools/portfolio_export.py PROJECT_DIR [--out DIR] [--markers FILE]

Looks only at allow-listed source files (never data, documents, secrets or env files), scans them
for keys, personal details and company markers, and prints WHERE each finding is, never the text.
With --out, writes a clean copy only when there are no findings at all. Exit code 1 if anything was found.
Review the copy yourself, and get your employer's permission, before publishing anything.
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ALLOW_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".md", ".yml", ".yaml", ".toml",
             ".txt", ".ini", ".cfg", ".sql", ".sh", ".ps1"}
ALLOW_NAMES = {"Dockerfile", "package.json", "tsconfig.json", ".gitignore", ".env.example",
               "requirements.txt"}
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build", ".next",
             "data", "uploads", "secrets", "certs", "backups", "logs", "output", "intermediate",
             "fixtures", "samples", "examples", "share", "pilot"}
MAX_BYTES = 300_000

BLOCK = {  # kind -> pattern
    "api-key": r"AIza[0-9A-Za-z_\-]{35}|\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{32,}|\bgh[pousr]_[A-Za-z0-9]{36}"
               r"|\bAKIA[0-9A-Z]{16}\b|\bgsk_[A-Za-z0-9]{40,}|\bhf_[A-Za-z0-9]{34}\b|\bxox[baprs]-[A-Za-z0-9-]{10,}",
    "private-key": r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY",
    "jwt": r"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
    "db-url-with-password": r"(?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql|redis|amqp)://[^\s:/'\"<>@]+:[^\s@'\"<>]{3,}@",
    "email": r"\b[A-Za-z0-9._%+-]+@(?!(?:example\.(?:com|org|net)|users\.noreply\.github\.com|localhost)\b)"
             r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b",
    "indian-phone": r"(?<![\d.])(?:\+91[- ]?)?[6-9]\d{4}[- ]?\d{5}(?![\d.])",
    "pan-number": r"\b[A-Z]{5}\d{4}[A-Z]\b",
    "whatsapp-id": r"\b\d{10,15}@(?:s\.whatsapp\.net|g\.us|lid)\b",
    "intl-phone": r"(?<![\w.])\+\d{1,3}[ -]?\d{6,12}\b|(?<!\d)91[6-9]\d{9}(?!\d)",
}
SECRET_ASSIGN = re.compile(r"""(?ix)\b(?:password|passwd|secret(?:_key)?|api[_-]?key|auth[_-]?token
                           |access[_-]?token)
                           ['"]?\s*[:=]\s*['"]([^'"\s]{8,})['"]""")
PLACEHOLDER = re.compile(r"(?i)^(?:your|change|example|dummy|placeholder|test|xxx|\*+|<|\$\{)|environ|getenv")
REVIEW = {
    "local-path": r"\b[A-Za-z]:[\\/]+[\w .()-]+|/home/\w+|/Users/\w+",
    "ip-address": r"(?<![\d.])(?!127\.0\.0\.1|0\.0\.0\.0)(?:\d{1,3}\.){3}\d{1,3}(?![\d.])",
    "aadhaar-like": r"(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\d)",
}
# Generic words only. Put your own company and client names in tools/markers.local.txt (git-ignored,
# one per line) or pass --markers FILE, so they never end up in this repository.
DEFAULT_MARKERS = ["confidential", "internal use only", "proprietary"]
LOCAL_MARKERS = Path(__file__).with_name("markers.local.txt")


def project_files(root: Path):
    """Tracked files for a git project, otherwise a walk that never enters skipped folders."""
    if (root / ".git").exists():
        cmd = ["git", "-C", str(root), "ls-files", "-z"]
        out = subprocess.run(cmd, capture_output=True, check=True).stdout
        paths = [root / p for p in out.decode("utf8", "replace").split("\0") if p]
    else:
        paths, stack = [], [root]
        while stack:
            for p in stack.pop().iterdir():
                if p.is_dir():
                    if p.name not in SKIP_DIRS:
                        stack.append(p)
                else:
                    paths.append(p)
    return [p for p in paths if p.is_file()]


def classify(root: Path, path: Path):
    """Returns None if the file may be examined, else the reason it is skipped."""
    rel = path.relative_to(root)
    if SKIP_DIRS & set(rel.parts[:-1]):
        return "skipped folder"
    if path.name.startswith(".env") and path.name != ".env.example":
        return "env file"
    if path.name not in ALLOW_NAMES and path.suffix.lower() not in ALLOW_EXT:
        return "file type not allowed"
    if path.stat().st_size > MAX_BYTES:
        return "too large"
    return None


def scan(text: str, markers):
    """Yields (severity, kind, line_number). Never yields the matched text."""
    compiled = [("BLOCK", k, re.compile(p)) for k, p in BLOCK.items()]
    compiled += [("REVIEW", k, re.compile(p)) for k, p in REVIEW.items()]
    words = "|".join(map(re.escape, markers))
    compiled.append(("REVIEW", "company-marker", re.compile(rf"(?i)\b(?:{words})\b")))
    for n, line in enumerate(text.splitlines(), 1):
        for severity, kind, rx in compiled:
            if rx.search(line):
                yield severity, kind, n
        for m in SECRET_ASSIGN.finditer(line):
            if not PLACEHOLDER.search(m[1]):
                yield "BLOCK", "hardcoded-secret", n


def run(root: Path, out: Path | None, markers):
    skipped, findings, kept = {}, [], []
    for path in sorted(project_files(root)):
        reason = classify(root, path)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        kept.append(path)
        rel = path.relative_to(root).as_posix()
        for severity, kind, n in scan(path.read_text("utf8", errors="ignore"), markers):
            findings.append((severity, kind, f"{rel}:{n}"))
    exported = False
    if out and not findings:
        for path in kept:
            target = out / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        exported = True
    return kept, skipped, findings, exported


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--markers", type=Path, help="extra words to flag, one per line")
    args = ap.parse_args(argv)
    markers = list(DEFAULT_MARKERS)
    for extra in (args.markers, LOCAL_MARKERS):
        if extra and extra.exists():
            markers += [m.strip() for m in extra.read_text("utf8").splitlines() if m.strip()]
    kept, skipped, findings, exported = run(args.project.resolve(), args.out, markers)
    print(f"{args.project.name}: {len(kept)} source files examined; "
          f"skipped {sum(skipped.values())} {skipped}")
    for severity, kind, where in findings:
        print(f"  {severity:6} {kind:22} {where}")
    print(f"findings: {len(findings)} ({sum(f[0] == 'BLOCK' for f in findings)} blocking)"
          f" | exported: {'yes -> ' + str(args.out) if exported else 'no'}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
