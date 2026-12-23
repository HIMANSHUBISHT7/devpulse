"""Browser test: clicks through the dashboard against a throwaway SQLite database.

Run from the repo root, with the app stopped (needs ports 8001 and 3001):
    uv run --no-project --with playwright==1.65.2 python e2e/dashboard.py

Uses the installed Edge on Windows, Playwright's Chromium elsewhere. Set E2E_OUT to keep the
screenshots and server log. Exits non-zero if any step fails.
"""

import base64
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("E2E_OUT") or tempfile.mkdtemp(prefix="devpulse-e2e-"))
DB = OUT / "e2e.db"
LOG = OUT / "servers.log"
WINDOWS = os.name == "nt"
CI = bool(os.environ.get("CI"))
# "Start today's task" asks GitHub about a declared github profile, and shared CI runners hit its
# anonymous rate limit (which is now an error, not an empty answer), so CI declares a gitlab profile.
PLATFORM = "gitlab" if CI else "github"

# Checked before anything starts: if the real app already holds a port, we would be testing
# (and writing to) the user's real database.
for port in (8001, 3001):
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            sys.exit(f"port {port} is already in use; stop the running app first")

DB.unlink(missing_ok=True)
base = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
api_env = {
    **base,
    "DATABASE_URL": f"sqlite+aiosqlite:///{DB.as_posix()}",
    "APP_SECRET_KEY": secrets.token_urlsafe(48),
    "CREDENTIAL_ENCRYPTION_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
}
web_env = {**base, "NEXT_PUBLIC_API_URL": "http://localhost:8001"}
log = open(LOG, "w")


def start(cmd, cwd, env):
    return subprocess.Popen(cmd, cwd=ROOT / cwd, env=env, stdout=log, stderr=log,
                            start_new_session=not WINDOWS)


def stop(proc):
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    elif proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)


def log_tail():
    return "\n".join(LOG.read_text(errors="replace").splitlines()[-30:])


def wait(url):
    for _ in range(90):
        try:
            urllib.request.urlopen(url, timeout=20)
            return
        except Exception:
            time.sleep(1)
    sys.exit(f"server never came up: {url}\n{log_tail()}")


results = []
errors = []


def step(name, fn):
    try:
        fn()
        results.append(("PASS", name))
    except Exception as e:
        results.append(("FAIL", f"{name}: {str(e).splitlines()[0][:200]}"))


procs = []
try:
    procs.append(start(["uv", "run", "uvicorn", "app.main:app", "--port", "8001"],
                       "backend", api_env))
    procs.append(start(["npm.cmd" if WINDOWS else "npm", "run", "dev", "--", "-p", "3001"],
                       "frontend", web_env))
    wait("http://localhost:8001/health")
    if not DB.exists():
        sys.exit("API is not using the throwaway database; aborting")
    wait("http://localhost:3001")

    with sync_playwright() as p:
        channel = os.environ.get("E2E_CHANNEL") or ("msedge" if WINDOWS else None)
        browser = p.chromium.launch(channel=channel, headless=True)
        # A time zone whose date differs from UTC right now, to catch UTC-vs-local date bugs
        zone = "Etc/GMT-14" if datetime.now(UTC).hour >= 12 else "Etc/GMT+12"
        page = browser.new_page(viewport={"width": 1000, "height": 900}, timezone_id=zone)
        page.set_default_timeout(60000)
        expect.set_options(timeout=60000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        text = page.get_by_text

        def button(name):
            return page.get_by_role("button", name=name, exact=True)

        def login(kind):
            page.get_by_placeholder("email").fill("e2e@example.com")
            page.get_by_placeholder("password (12+ chars)").fill("e2e-password-123456")
            button(kind).click()
            expect(button("Start today's task")).to_be_visible()

        page.goto("http://localhost:3001")
        page.wait_for_load_state("networkidle")

        def s_title_font():
            expect(page).to_have_title("DevPulse AI")
            font = page.evaluate("getComputedStyle(document.body).fontFamily")
            assert "Geist" in font, font

        step("title and font", s_title_font)
        step("first-time setup", lambda: login("First-time setup"))

        def add_profile(user):
            page.get_by_label("platform", exact=True).fill(PLATFORM)
            page.get_by_label("username", exact=True).fill(user)
            button("Add profile").click()

        def s_add():
            add_profile("HIMANSHUBISHT7")
            expect(text("unverified")).to_be_visible()

        def s_verify():
            button("Verify").click()
            expect(text("connected (api)")).to_be_visible()

        def s_dup():
            add_profile("HIMANSHUBISHT7")
            expect(text("that record already exists")).to_be_visible()

        def s_bad():
            add_profile("a/b")
            expect(text("should match pattern")).to_be_visible()

        step("add profile", s_add)
        if not CI:  # live GitHub call; shared CI runners hit its anonymous rate limit
            step("verify profile live", s_verify)
        step("duplicate shows readable error", s_dup)
        step("bad username shows readable error", s_bad)

        def s_plan():
            button("Start today's task").dblclick()  # a double click must not store two plans
            expect(button("I did this").first).to_be_visible()
            planned = int(re.search(r"0 of ([1-9]\d*) completed", text(re.compile(r"0 of [1-9]\d* completed")).first
                                    .inner_text()).group(1))
            assert button("I did this").count() == planned, f"{planned} planned, plan on screen differs"

        def s_noevidence():
            button("I did this").first.click()
            expect(text("at least 3 characters")).to_be_visible()

        def s_done():
            page.get_by_placeholder("evidence (link / note, required)").first.fill("e2e evidence")
            button("I did this").first.click()
            expect(text("Done by you")).to_be_visible()
            # the number of planned tasks depends on live profile data, so match any total
            expect(text(re.compile(r"1 of \d+ completed")).first).to_be_visible()
            expect(page.get_by_role("alert").filter(has_text="at least 3")).to_have_count(0)

        step("start today's task", s_plan)
        step("empty evidence rejected", s_noevidence)
        step("complete a task and report updates", s_done)

        def s_snapshot():
            local = page.evaluate("new Date().toLocaleDateString('en-CA')")
            assert local != page.evaluate("new Date().toISOString().slice(0, 10)")
            page.get_by_title("easy").fill("10")
            button("Save snapshot").click()
            expect(text(f"leetcode: 10 solved (0 hard) on {local}")).to_be_visible()

        def s_skill():
            page.get_by_placeholder("skill, e.g. Python").fill("Python")
            with page.expect_response(
                    lambda r: r.url.endswith("/skills") and r.request.method == "PUT") as r:
                button("Save").click()
            assert r.value.ok, r.value.status

        def s_learning():
            page.get_by_placeholder("what will you study?").fill("LLM APIs")
            button("Add").nth(0).click()
            expect(text("LLM APIs (45 min): todo")).to_be_visible()
            page.once("dialog", lambda d: d.accept("short"))
            button("Complete").click()
            expect(text("at least 20 characters")).to_be_visible()
            page.once("dialog", lambda d: d.accept("a request has a model, max_tokens, messages"))
            button("Complete").click()
            expect(text("LLM APIs (45 min): done")).to_be_visible()

        def s_cert():
            page.get_by_placeholder("certification name").fill("AZ-900")
            page.get_by_placeholder("issuer").fill("Microsoft")
            button("Add").nth(1).click()
            expect(text("AZ-900 (Microsoft): planned")).to_be_visible()
            page.once("dialog", lambda d: d.accept("https://example.com/proof"))
            button("Mark earned").click()
            expect(text("AZ-900 (Microsoft): earned")).to_be_visible()

        def s_weekly():
            expect(text(re.compile(r"Tasks: 1 of \d+ completed"))).to_be_visible()
            expect(text("Learning: 45 min", exact=False)).to_be_visible()

        def s_phone():
            page.set_viewport_size({"width": 375, "height": 800})
            page.screenshot(path=str(OUT / "phone.png"), full_page=True)
            width = page.evaluate("document.documentElement.scrollWidth")
            assert width <= 375, f"page is {width}px wide on a 375px screen"

        def s_dark():
            def background():
                return page.evaluate("getComputedStyle(document.body).backgroundColor")
            light = background()
            page.set_viewport_size({"width": 1100, "height": 900})
            page.emulate_media(color_scheme="dark")
            assert background() != light, "dark system setting did not change the page"
            page.wait_for_timeout(500)  # let button colour transitions finish
            page.screenshot(path=str(OUT / "dark.png"), full_page=True)
            page.emulate_media(color_scheme="light")

        def s_relogin():
            button("Log out").click()
            login("Log in")

        step("save practice snapshot with the local date", s_snapshot)
        step("save skill", s_skill)
        step("learning add, reject short notes, complete", s_learning)
        step("certification add and mark earned", s_cert)
        step("weekly report reflects today's records", s_weekly)
        page.screenshot(path=str(OUT / "dashboard.png"), full_page=True)
        step("no sideways scroll on a phone", s_phone)
        step("dark theme follows the system", s_dark)
        step("log out and log in", s_relogin)
        browser.close()
finally:
    for proc in procs:
        stop(proc)

for status, name in results:
    print(status, name)
# 409 and 422 responses are expected from the rejection steps above
unexpected = [e for e in errors if not any(code in e for code in ("409", "422"))]
print("unexpected browser errors:", unexpected[:5] or "none")
if unexpected or any(status == "FAIL" for status, _ in results):
    print(log_tail())
    sys.exit(1)
