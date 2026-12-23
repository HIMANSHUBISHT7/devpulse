"use client";

import { type SyntheticEvent, useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Tracker } from "@/components/tracker";

// 8001, not 8000: another local project listens on 8000 and would receive the login password.
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001";

type Task = {
  id: number; title: string; track: "you" | "agent"; minutes: number; why: string;
  status: "todo" | "done"; completed_by: string | null; evidence: string | null;
};
type Report = {
  planned: number; completed: number; you_did: string[]; agent_did: string[];
  not_done: string[]; needs_understanding: string[]; note: string;
};
type Profile = { id: number; platform: string; username: string; status: string; source: string };

export function Dashboard() {
  const [token, setToken] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState("");
  const [starting, setStarting] = useState(false);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [evidence, setEvidence] = useState<Record<number, string>>({});

  useEffect(() => {
    // Hydrate from sessionStorage after mount (reading it during render would mismatch SSR).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    try { setToken(sessionStorage.getItem("dp_token")); } catch { /* storage blocked */ }
  }, []);

  const call = useCallback(async (path: string, init?: RequestInit) => {
    const r = await fetch(`${API}${path}`, {
      ...init,
      headers: {
        "content-type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
    if (!r.ok) {
      const { detail } = await r.json().catch(() => ({ detail: undefined }));
      // validation errors (422) arrive as a list, everything else as a string
      throw new Error(typeof detail === "string" ? detail : (detail?.[0]?.msg ?? `HTTP ${r.status}`));
    }
    return r.json();
  }, [token]);

  const refresh = useCallback(async () => {
    if (!token) return;
    try {
      setProfiles(await call("/profiles"));
      setReport(await call("/daily/report"));
    } catch (e) { setMsg(String(e)); }
  }, [token, call]);

  // Loads server data when a token becomes available.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void refresh(); }, [refresh]);

  async function auth(kind: "setup" | "login") {
    setMsg("");
    try {
      if (kind === "setup") await call("/auth/setup", { method: "POST", body: JSON.stringify({ email, password }) });
      const t = await call("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      sessionStorage.setItem("dp_token", t.access_token);
      setToken(t.access_token);
    } catch (e) { setMsg(String(e)); }
  }

  async function startToday() {
    setMsg("");
    setStarting(true);
    try { setTasks((await call("/daily/start", { method: "POST" })).tasks); await refresh(); }
    catch (e) { setMsg(String(e)); }
    finally { setStarting(false); }
  }

  async function complete(t: Task, by: "you" | "agent") {
    setMsg("");
    try {
      const done = await call(`/daily/tasks/${t.id}/complete`, {
        method: "POST", body: JSON.stringify({ completed_by: by, evidence: evidence[t.id] ?? "" }),
      });
      setTasks((ts) => ts.map((x) => (x.id === t.id ? done : x)));
      await refresh();
    } catch (e) { setMsg(String(e)); }
  }

  async function addProfile(e: SyntheticEvent<HTMLFormElement>) {
    e.preventDefault();
    setMsg("");
    const form = e.currentTarget;
    try {
      await call("/profiles", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
      form.reset();
      await refresh();
    } catch (err) { setMsg(String(err)); }
  }

  async function verify(p: Profile) {
    setMsg("");
    try { await call(`/profiles/${p.id}/verify`, { method: "POST" }); await refresh(); }
    catch (e) { setMsg(String(e)); }
  }

  if (!token) {
    return (
      <form className="card mt-8 max-w-sm space-y-3" onSubmit={(e) => { e.preventDefault(); void auth("login"); }}>
        <input className="w-full" type="email" aria-label="email" autoComplete="username" placeholder="email"
          value={email} onChange={(e) => setEmail(e.target.value)} />
        <input className="w-full" type="password" aria-label="password" autoComplete="current-password"
          placeholder="password (12+ chars)" value={password} onChange={(e) => setPassword(e.target.value)} />
        <div className="flex gap-2">
          <Button type="submit">Log in</Button>
          <Button variant="outline" onClick={() => auth("setup")}>First-time setup</Button>
        </div>
        {msg && <p role="alert" className="text-sm text-destructive">{msg}</p>}
      </form>
    );
  }

  return (
    <section className="mt-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button size="lg" disabled={starting} onClick={startToday}>Start today&apos;s task</Button>
        <Button variant="ghost" onClick={() => { sessionStorage.removeItem("dp_token"); setToken(null); }}>
          Log out
        </Button>
      </div>
      {msg && <p role="alert" className="sticky top-0 z-10 bg-background py-2 text-sm text-destructive">{msg}</p>}

      <div className="card">
        <h2 className="text-lg font-semibold">Today&apos;s plan</h2>
        {tasks.length === 0 && <p className="text-sm text-muted-foreground">Press the button to build it.</p>}
        <ul className="mt-3 space-y-3">
          {tasks.map((t) => (
            <li key={t.id} className="rounded-lg border p-3">
              <p className="font-medium">
                <span className={`mr-2 rounded-full bg-muted px-2 py-0.5 text-xs uppercase ${t.track === "you" ? "text-primary" : "text-muted-foreground"}`}>{t.track}</span>
                {t.title} <span className="text-sm text-muted-foreground">({t.minutes} min)</span>
              </p>
              <p className="text-sm text-muted-foreground">Why: {t.why}</p>
              {t.status === "done" ? (
                <p className="mt-2 text-sm text-success">Done by {t.completed_by}: {t.evidence}</p>
              ) : (
                <div className="mt-2 flex gap-2">
                  <input className="flex-1" placeholder="evidence (link / note, required)"
                    value={evidence[t.id] ?? ""} onChange={(e) => setEvidence({ ...evidence, [t.id]: e.target.value })} />
                  <Button size="sm" onClick={() => complete(t, t.track)}>I did this</Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>

      <div className="grid items-start gap-6 md:grid-cols-2">
        {report && (
          <div className="card">
            <h2 className="text-lg font-semibold">Today&apos;s report</h2>
            <p className="mt-1 text-2xl font-semibold">{report.completed} of {report.planned} completed</p>
            {/* Tailwind's border reset drops the native look, so the parts are coloured here */}
            <progress aria-label="tasks completed today"
              className="mb-3 block h-2 w-full appearance-none overflow-hidden rounded-full [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-muted [&::-webkit-progress-value]:bg-primary"
              value={report.completed} max={report.planned || 1} />
            <p className="text-sm"><b>You did:</b> {report.you_did.join("; ") || "nothing yet"}</p>
            <p className="text-sm"><b>Agent did:</b> {report.agent_did.join("; ") || "nothing yet"}</p>
            <p className="text-sm"><b>Not done:</b> {report.not_done.join("; ") || "none"}</p>
            <p className="mt-2 text-xs text-muted-foreground">{report.note}</p>
          </div>
        )}

        <div className="card">
          <h2 className="text-lg font-semibold">Profiles</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {profiles.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="font-medium">{p.platform}</span>
                <span className="text-muted-foreground">{p.username}</span>
                <span className={`ml-auto rounded-full bg-muted px-2 py-0.5 text-xs ${p.status === "connected" ? "text-success" : "text-muted-foreground"}`}>
                  {p.status}{p.status === "connected" ? ` (${p.source})` : ""}
                </span>
                <Button size="sm" variant="outline" onClick={() => verify(p)}>Verify</Button>
              </li>
            ))}
          </ul>
          <form className="mt-3 flex flex-wrap gap-2" onSubmit={addProfile}>
            <input className="flex-1" name="platform" aria-label="platform" placeholder="platform, e.g. github" required />
            <input className="flex-1" name="username" aria-label="username" placeholder="username" required />
            <Button size="sm" type="submit">Add profile</Button>
          </form>
        </div>
      </div>
      <Tracker call={call} changed={report} />
    </section>
  );
}
