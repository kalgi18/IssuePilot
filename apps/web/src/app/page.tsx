import { AnalyzeForm, RecentAnalyses } from "@/components/analyze-form";
import { SystemStatus } from "@/components/system-status";
import { ThemeToggle } from "@/components/theme-toggle";

export default function HomePage() {
  return (
    <div className="mx-auto min-h-screen max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="font-display text-3xl font-bold tracking-tight sm:text-4xl">
            IssuePilot
          </p>
          <p className="mt-2 max-w-2xl text-base text-ink-muted">
            Open source contribution assistant — map a GitHub issue onto the right files,
            symbols, tests, and risks with local AI.
          </p>
        </div>
        <ThemeToggle />
      </header>

      <main className="mt-10 grid gap-6 lg:grid-cols-[1.4fr_0.9fr]">
        <div className="space-y-6">
          <AnalyzeForm />
        </div>
        <aside className="space-y-6">
          <SystemStatus />
          <RecentAnalyses />
          <section className="panel p-5">
            <h2 className="text-sm font-semibold tracking-wide">Indexing</h2>
            <p className="mt-2 text-sm text-ink-muted">
              Incremental indexing reuses unchanged files by content hash. Call
              index on a registered repository to clone, parse symbols, and store
              chunks locally.
            </p>
            <div className="mt-4 h-2 overflow-hidden rounded-full bg-line/70">
              <div className="h-full w-[28%] rounded-full bg-accent/70" />
            </div>
            <p className="mt-2 font-mono text-xs text-ink-muted">Phase 3 incremental AST index</p>
          </section>
        </aside>
      </main>
    </div>
  );
}
