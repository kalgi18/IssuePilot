"use client";

import { useEffect, useState, useTransition } from "react";
import { api, type Analysis } from "@/lib/api";
import { cn } from "@/lib/utils";

export function AnalyzeForm() {
  const [repositoryUrl, setRepositoryUrl] = useState("https://github.com/");
  const [issue, setIssue] = useState("");
  const [uiMode, setUiMode] = useState<"beginner" | "advanced">("beginner");
  const [result, setResult] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    startTransition(async () => {
      try {
        const analysis = await api.analyze({
          repository_url: repositoryUrl.trim(),
          issue: issue.trim(),
          ui_mode: uiMode,
        });
        setResult(analysis);
        window.location.href = `/analyses/${analysis.id}`;
      } catch (err) {
        setError(err instanceof Error ? err.message : "Analyze failed");
      }
    });
  }

  return (
    <section className="panel p-6 sm:p-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-accent">
            Analyze
          </p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight">
            Repository + issue
          </h2>
          <p className="mt-2 max-w-xl text-sm text-ink-muted">
            IssuePilot fetches the GitHub issue, can clone/scan the repository, and will
            produce a grounded implementation plan. Retrieval and planning land in later
            phases — Phase 2 stores real issue content and repository metadata.
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-line p-1 text-xs">
          {(["beginner", "advanced"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => setUiMode(mode)}
              className={cn(
                "rounded-md px-3 py-1.5 capitalize",
                uiMode === mode
                  ? "bg-accent text-white dark:text-canvas"
                  : "text-ink-muted hover:text-ink",
              )}
            >
              {mode}
            </button>
          ))}
        </div>
      </div>

      <form onSubmit={onSubmit} className="mt-8 space-y-5">
        <label className="block">
          <span className="text-sm font-medium">Repository</span>
          <input
            required
            value={repositoryUrl}
            onChange={(e) => setRepositoryUrl(e.target.value)}
            placeholder="https://github.com/owner/repo"
            className={cn(
              "mt-1.5 w-full rounded-lg border border-line bg-canvas px-3 py-2.5",
              "font-mono text-sm outline-none ring-accent focus:ring-2",
            )}
          />
        </label>
        <label className="block">
          <span className="text-sm font-medium">Issue</span>
          <input
            required
            value={issue}
            onChange={(e) => setIssue(e.target.value)}
            placeholder="#483 or https://github.com/owner/repo/issues/483"
            className={cn(
              "mt-1.5 w-full rounded-lg border border-line bg-canvas px-3 py-2.5",
              "font-mono text-sm outline-none ring-accent focus:ring-2",
            )}
          />
        </label>
        <button
          type="submit"
          disabled={pending}
          className={cn(
            "inline-flex items-center justify-center rounded-lg bg-accent px-5 py-2.5",
            "text-sm font-semibold text-white dark:text-canvas",
            "disabled:cursor-not-allowed disabled:opacity-60",
          )}
        >
          {pending ? "Submitting…" : "Analyze issue"}
        </button>
      </form>

      {error && (
        <p className="mt-4 rounded-lg border border-bad/30 bg-bad/10 px-3 py-2 text-sm text-bad">
          {error}
        </p>
      )}

      {result && (
        <div className="mt-4 rounded-lg border border-ok/30 bg-ok/10 px-3 py-3 text-sm">
          <p className="font-medium text-ok">Analysis #{result.id} accepted</p>
          <p className="mt-1 text-ink-muted">
            Status: {result.status}. Opening analysis workspace…
          </p>
        </div>
      )}
    </section>
  );
}

export function RecentAnalyses() {
  const [items, setItems] = useState<Analysis[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .listAnalyses()
      .then((rows) => {
        if (!cancelled) setItems(rows);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="panel p-5">
      <h2 className="text-sm font-semibold tracking-wide">Recent analyses</h2>
      {error && <p className="mt-3 text-sm text-ink-muted">History unavailable until the API is running.</p>}
      {!error && items.length === 0 && (
        <p className="mt-3 text-sm text-ink-muted">No analyses yet. Submit one above.</p>
      )}
      <ul className="mt-3 divide-y divide-line">
        {items.map((a) => (
          <li key={a.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
            <a href={`/analyses/${a.id}`} className="hover:text-accent">
              <div className="font-medium">Analysis #{a.id}</div>
              <div className="text-ink-muted">
                repo {a.repository_id} · {a.ui_mode} · {a.llm_model || "model pending"}
              </div>
            </a>
            <span className="rounded-md border border-line px-2 py-0.5 text-xs capitalize text-ink-muted">
              {a.status}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
