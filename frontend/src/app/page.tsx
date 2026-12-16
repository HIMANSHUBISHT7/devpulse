import { Dashboard } from "@/components/dashboard";

export default function Home() {
  return (
    // w-full: body is a flex column, where mx-auto alone would shrink the page to its content
    <main className="mx-auto w-full max-w-5xl p-4 sm:p-8">
      <div aria-hidden className="mb-4 h-1.5 w-20 rounded-full bg-linear-to-r from-sky-500 via-indigo-500 to-rose-500" />
      <h1 className="text-3xl font-bold tracking-tight">DevPulse AI</h1>
      <p className="mt-2 max-w-xl text-muted-foreground">
        Engineering activity, verified from real sources. Nothing shows as connected until a live
        check succeeds.
      </p>
      <Dashboard />
    </main>
  );
}
