"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Call = (path: string, init?: RequestInit) => Promise<any>;
const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });
const inp = "rounded border p-1 text-sm";
// local date as YYYY-MM-DD; toISOString() is UTC and gives yesterday before 05:30 in India
const today = () => new Date().toLocaleDateString("en-CA");

type Cited = { title: string; cite: string };
type Weekly = {
  week: string;
  tasks: { planned: number; completed: number; you: Cited[]; agent: Cited[] };
  practice: { platform: string; latest_total: number; solved_this_week: number | null; cites: string[] }[];
  learning: { minutes: number; items: Cited[] };
  certifications_earned: { name: string; cite: string }[];
  notes: string[];
};
const cited = (xs: Cited[]) => xs.map((x) => `${x.title} (${x.cite})`).join("; ") || "nothing recorded";

export function Tracker({ call, changed }: { call: Call; changed: unknown }) {
  const [week, setWeek] = useState<Weekly | null>(null);
  const [practice, setPractice] = useState<{ platforms: { platform: string; total: number; hard: number; taken_on: string; solved_since_previous: number | null }[] } | null>(null);
  const [gaps, setGaps] = useState<{ skill: string; level: number }[]>([]);
  const [learning, setLearning] = useState<{ id: number; title: string; minutes: number; status: string }[]>([]);
  const [certs, setCerts] = useState<{ id: number; name: string; issuer: string; status: string }[]>([]);
  const [msg, setMsg] = useState("");
  const [f, setF] = useState({ platform: "leetcode", easy: "0", medium: "0", hard: "0", evidence: "", skill: "", level: "3", title: "", minutes: "45", cert: "", issuer: "" });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  const load = useCallback(async () => {
    try {
      setPractice(await call("/practice/summary"));
      setGaps((await call("/skills/gaps")).gaps.slice(0, 5));
      setLearning(await call("/learning"));
      setCerts(await call("/certifications"));
      setWeek(await call("/reports/weekly"));
    } catch (e) { setMsg(String(e)); }
  }, [call]);
  // `changed` is the dashboard's daily report: completing a task there refreshes this weekly one too
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void load(); }, [load, changed]);

  async function run(fn: () => Promise<unknown>) {
    setMsg("");
    try { await fn(); await load(); } catch (e) { setMsg(String(e)); }
  }

  return (
    <div className="space-y-8">
      {msg && <p role="alert" className="sticky top-0 z-10 bg-background py-2 text-sm text-red-600">{msg}</p>}

      {week && (
        <div>
          <h2 className="text-xl font-semibold">Weekly report</h2>
          <p className="text-sm text-muted-foreground">{week.week}</p>
          <p className="text-sm">Tasks: {week.tasks.completed} of {week.tasks.planned} completed</p>
          <p className="text-sm"><b>You did:</b> {cited(week.tasks.you)}</p>
          <p className="text-sm"><b>Agent did:</b> {cited(week.tasks.agent)}</p>
          <p className="text-sm"><b>Practice (self-reported):</b> {week.practice.map((p) =>
            `${p.platform} ${p.latest_total} solved${p.solved_this_week === null ? "" : `, +${p.solved_this_week} this week`} (${p.cites.join(", ")})`
          ).join("; ") || "no snapshot this week"}</p>
          <p className="text-sm"><b>Learning:</b> {week.learning.minutes} min. {cited(week.learning.items)}</p>
          <p className="text-sm"><b>Certifications:</b> {week.certifications_earned.map((c) => `${c.name} (${c.cite})`).join("; ") || "none this week"}</p>
          <p className="text-xs text-muted-foreground">{week.notes.join(" ")}</p>
        </div>
      )}

      <div>
        <h2 className="text-xl font-semibold">Practice (self-reported)</h2>
        <ul className="text-sm">{practice?.platforms.map((p) => (
          <li key={p.platform}>{p.platform}: {p.total} solved ({p.hard} hard) on {p.taken_on}
            {p.solved_since_previous !== null && ` (+${p.solved_since_previous} since previous)`}</li>))}</ul>
        <div className="mt-2 flex flex-wrap gap-2">
          <input className={inp} value={f.platform} onChange={set("platform")} placeholder="platform" />
          {(["easy", "medium", "hard"] as const).map((k) => (
            <label key={k} className="text-sm capitalize">{k} <input className={`${inp} w-20`} type="number" min={0} value={f[k]} onChange={set(k)} title={k} /></label>))}
          <input className={inp} value={f.evidence} onChange={set("evidence")} placeholder="evidence (link/note)" />
          <Button size="sm" onClick={() => run(() => call("/practice/snapshots", post({
            platform: f.platform, taken_on: today(),
            easy: +f.easy, medium: +f.medium, hard: +f.hard, evidence: f.evidence || null })))}>Save snapshot</Button>
        </div>
      </div>

      <div>
        <h2 className="text-xl font-semibold">Skills (self-rated 0-5)</h2>
        <p className="text-sm text-muted-foreground">Top gaps: {gaps.map((g) => `${g.skill} (${g.level})`).join(", ") || "none"}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          <input className={inp} value={f.skill} onChange={set("skill")} placeholder="skill, e.g. Python" />
          <label className="text-sm">Level <input className={`${inp} w-16`} type="number" min={0} max={5} value={f.level} onChange={set("level")} /></label>
          <Button size="sm" onClick={() => run(() => call("/skills", { method: "PUT", body: JSON.stringify({ name: f.skill, level: +f.level }) }))}>Save</Button>
        </div>
      </div>

      <div>
        <h2 className="text-xl font-semibold">Learning</h2>
        <ul className="text-sm">{learning.map((l) => (
          <li key={l.id} className="flex flex-wrap items-center gap-2">{l.title} ({l.minutes} min): {l.status}
            {l.status === "todo" && <Button size="sm" variant="outline" onClick={() => {
              const notes = window.prompt("What did you learn? (min 20 characters, your own words)");
              if (notes) void run(() => call(`/learning/${l.id}/complete`, post({ notes })));
            }}>Complete</Button>}</li>))}</ul>
        <div className="mt-2 flex flex-wrap gap-2">
          <input className={inp} value={f.title} onChange={set("title")} placeholder="what will you study?" />
          <label className="text-sm">Minutes <input className={`${inp} w-20`} type="number" min={5} value={f.minutes} onChange={set("minutes")} /></label>
          <Button size="sm" onClick={() => run(() => call("/learning", post({ title: f.title, minutes: +f.minutes })))}>Add</Button>
        </div>
      </div>

      <div>
        <h2 className="text-xl font-semibold">Certifications</h2>
        <ul className="text-sm">{certs.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-2">{c.name} ({c.issuer}): {c.status}
            {c.status !== "earned" && <Button size="sm" variant="outline" onClick={() => {
              const url = window.prompt("Proof URL (required to mark earned)");
              if (url) void run(() => call(`/certifications/${c.id}`, { method: "PUT", body: JSON.stringify({ status: "earned", credential_url: url, earned_on: today() }) }));
            }}>Mark earned</Button>}</li>))}</ul>
        <div className="mt-2 flex flex-wrap gap-2">
          <input className={inp} value={f.cert} onChange={set("cert")} placeholder="certification name" />
          <input className={inp} value={f.issuer} onChange={set("issuer")} placeholder="issuer" />
          <Button size="sm" onClick={() => run(() => call("/certifications", post({ name: f.cert, issuer: f.issuer })))}>Add</Button>
        </div>
      </div>
    </div>
  );
}
