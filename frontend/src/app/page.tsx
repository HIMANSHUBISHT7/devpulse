import { Dashboard } from "@/components/dashboard";

export default function Home() {
  return (
    <main className="mx-auto max-w-3xl p-8">
      <h1 className="text-3xl font-bold">DevPulse AI</h1>
      <p className="mt-2 text-muted-foreground">
        Engineering activity, verified from real sources. Nothing shows as connected until a live
        check succeeds.
      </p>
      <Dashboard />
    </main>
  );
}
