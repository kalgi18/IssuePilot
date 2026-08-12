"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  api,
  type Analysis,
  type ImplementationPlan,
} from "@/lib/api";
import { ThemeToggle } from "@/components/theme-toggle";
import { cn } from "@/lib/utils";

type Tab = "overview" | "code" | "plan" | "tests" | "risks" | "graph" | "retrieval";

export default function AnalysisPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [plan, setPlan] = useState<ImplementationPlan | null>(null);
  const [issue, setIssue] = useState<{ number: number; title: string; body?: string | null } | null>(
    null,
  );
  const [graph, setGraph] = useState<{ nodes: unknown[]; edges: unknown[] } | null>(null);
  const [retrieval, setRetrieval] = useState<unknown>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [advanced, setAdvanced] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openStep, setOpenStep] = useState<number | null>(1);

  useEffect(() => {
    if (!Number.isFinite(id)) return;
    let cancelled = false;
    let timer: ReturnType<typeof setInterval> | undefined;

    async function load() {
      try {
        const [a, issueData] = await Promise.all([api.getAnalysis(id), api.getIssue(id)]);
        if (cancelled) return;
        setAnalysis(a);
        setIssue(issueData);
        setAdvanced(a.ui_mode === "advanced");
        if (a.status === "completed" || a.status === "failed") {
          const [p, g, r] = await Promise.all([
            api.getPlan(id),
            api.getAnalysisGraph(id),
            api.getRetrieval(id),
          ]);
          if (cancelled) return;
          setPlan(p.plan);
          setGraph(g);
          setRetrieval(r.trace);
          if (timer) clearInterval(timer);
        }
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load");
      }
    }

    load();
    timer = setInterval(load, 2000);
    return () => {
      cancelled = true;
      if (timer) clearInterval(timer);
    };
  }, [id]);

  const tabs = useMemo(() => {
    const base: Tab[] = ["overview", "code", "plan", "tests", "risks", "graph"];
    return advanced ? [...base, "retrieval"] : base;
  }, [advanced]);

  const progress = (analysis?.progress ?? []) as Array<{ step?: string; message?: string }>;

  return (
    <div className="mx-auto min-h-screen max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/" className="text-sm text-accent hover:underline">
            ← Dashboard
          </Link>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">
            {issue ? `Issue #${issue.number}: ${issue.title}` : `Analysis #${id}`}
          </h1>
          <p className="mt-1 text-sm text-ink-muted">
            Status: {analysis?.status ?? "loading"}
            {analysis?.llm_model ? ` · model ${analysis.llm_model}` : ""}
            {typeof plan?.overall_confidence === "number"
              ? ` · confidence ${(plan.overall_confidence * 100).toFixed(0)}%`
              : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="rounded-lg border border-line px-3 py-1.5 text-xs"
            onClick={() => setAdvanced((v) => !v)}
          >
            {advanced ? "Advanced" : "Beginner"}
          </button>
          <ThemeToggle />
        </div>
      </header>

      {error && (
        <p className="mt-4 rounded-lg border border-bad/30 bg-bad/10 px-3 py-2 text-sm text-bad">
          {error}
        </p>
      )}

      <div className="mt-6 flex flex-col gap-6 lg:flex-row">
        <nav className="panel flex shrink-0 flex-row gap-1 overflow-x-auto p-2 lg:w-44 lg:flex-col">
          {tabs.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={cn(
                "rounded-md px-3 py-2 text-left text-sm capitalize",
                tab === t ? "bg-accent/15 text-accent" : "text-ink-muted hover:text-ink",
              )}
            >
              {t}
            </button>
          ))}
        </nav>

        <section className="panel min-w-0 flex-1 p-5 sm:p-6">
          {tab === "overview" && (
            <div className="space-y-4">
              <h2 className="text-lg font-semibold">Issue summary</h2>
              <p className="whitespace-pre-wrap text-sm text-ink-muted">
                {plan?.issue_summary || issue?.body || "Waiting for analysis…"}
              </p>
              {plan?.root_cause_or_required_behavior && (
                <>
                  <h3 className="font-medium">Required behavior</h3>
                  <p className="text-sm text-ink-muted">{plan.root_cause_or_required_behavior}</p>
                </>
              )}
              <h3 className="font-medium">Progress</h3>
              <ul className="space-y-1 font-mono text-xs text-ink-muted">
                {progress.map((p, i) => (
                  <li key={`${p.step}-${i}`}>
                    ✓ {p.message || p.step}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {tab === "code" && (
            <div className="space-y-4">
              <h2 className="text-lg font-semibold">Relevant code</h2>
              {(plan?.relevant_files ?? []).length === 0 && (
                <p className="text-sm text-ink-muted">No validated file citations yet.</p>
              )}
              {(plan?.relevant_files ?? []).map((f) => (
                <article key={`${f.file_path}-${f.start_line}`} className="rounded-lg border border-line p-4">
                  <div className="font-mono text-sm">{f.file_path}</div>
                  <div className="mt-1 text-xs text-ink-muted">
                    {f.symbol ? `Symbol: ${f.symbol} · ` : ""}
                    Lines {f.start_line}-{f.end_line} · Confidence {(f.confidence * 100).toFixed(0)}%
                  </div>
                  <p className="mt-2 text-sm">{f.relevance_reason}</p>
                </article>
              ))}
            </div>
          )}

          {tab === "plan" && (
            <div className="space-y-4">
              <h2 className="text-lg font-semibold">Implementation plan</h2>
              {plan?.implementation_strategy && (
                <p className="text-sm text-ink-muted">{plan.implementation_strategy}</p>
              )}
              {(plan?.steps ?? []).map((step) => (
                <div key={step.order} className="rounded-lg border border-line">
                  <button
                    type="button"
                    className="flex w-full items-center justify-between px-4 py-3 text-left"
                    onClick={() => setOpenStep(openStep === step.order ? null : step.order)}
                  >
                    <span className="font-medium">
                      Step {step.order}: {step.title}
                    </span>
                    <span className="text-xs text-ink-muted">
                      {(step.confidence * 100).toFixed(0)}%
                    </span>
                  </button>
                  {openStep === step.order && (
                    <div className="space-y-2 border-t border-line px-4 py-3 text-sm">
                      <p>
                        <span className="text-ink-muted">File:</span>{" "}
                        <code className="font-mono">{step.file_path}</code>
                      </p>
                      {step.symbol && (
                        <p>
                          <span className="text-ink-muted">Symbol:</span> {step.symbol}
                        </p>
                      )}
                      <p>{step.change_summary}</p>
                      <p className="text-ink-muted">{step.reasoning}</p>
                      <p className="text-xs text-ink-muted">Evidence: {step.evidence}</p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {tab === "tests" && (
            <div className="grid gap-6 sm:grid-cols-2">
              <div>
                <h2 className="text-lg font-semibold">Existing tests</h2>
                <ul className="mt-3 space-y-2 text-sm">
                  {(plan?.tests_to_update ?? []).map((t, i) => (
                    <li key={i} className="rounded-lg border border-line p-3">
                      <div className="font-mono text-xs">{t.file_path || "—"}</div>
                      <div className="mt-1">{t.description}</div>
                    </li>
                  ))}
                  {(plan?.tests_to_update ?? []).length === 0 && (
                    <li className="text-ink-muted">None identified yet.</li>
                  )}
                </ul>
              </div>
              <div>
                <h2 className="text-lg font-semibold">Suggested tests</h2>
                <ul className="mt-3 space-y-2 text-sm">
                  {(plan?.tests_to_add ?? []).map((t, i) => (
                    <li key={i} className="rounded-lg border border-line p-3">
                      <div className="text-xs uppercase text-accent">Suggested</div>
                      <div className="mt-1">{t.description}</div>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {tab === "risks" && (
            <div className="space-y-4">
              <h2 className="text-lg font-semibold">Risks & edge cases</h2>
              {(plan?.risks ?? []).map((r, i) => (
                <div key={i} className="rounded-lg border border-line p-3 text-sm">
                  <div className="text-xs uppercase text-warn">{r.severity}</div>
                  <div className="mt-1">{r.description}</div>
                  {r.mitigation && <div className="mt-1 text-ink-muted">{r.mitigation}</div>}
                </div>
              ))}
              {(plan?.edge_cases ?? []).map((e, i) => (
                <div key={`e-${i}`} className="rounded-lg border border-line p-3 text-sm">
                  {e.description}
                </div>
              ))}
              {(plan?.commands_to_run ?? []).length > 0 && (
                <>
                  <h3 className="font-medium">Suggested commands</h3>
                  <ul className="font-mono text-xs text-ink-muted">
                    {(plan?.commands_to_run ?? []).map((c) => (
                      <li key={c}>{c}</li>
                    ))}
                  </ul>
                </>
              )}
              {(plan?.unknowns ?? []).length > 0 && (
                <>
                  <h3 className="font-medium">Verify manually</h3>
                  <ul className="list-disc space-y-1 pl-5 text-sm text-ink-muted">
                    {(plan?.unknowns ?? []).map((u) => (
                      <li key={u}>{u}</li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          )}

          {tab === "graph" && (
            <div className="space-y-3">
              <h2 className="text-lg font-semibold">Dependency subgraph</h2>
              <p className="text-sm text-ink-muted">
                Relevant relationships only — not the full repository.
              </p>
              <pre className="overflow-auto rounded-lg bg-canvas p-3 font-mono text-xs">
                {JSON.stringify(graph, null, 2)}
              </pre>
            </div>
          )}

          {tab === "retrieval" && advanced && (
            <div className="space-y-3">
              <h2 className="text-lg font-semibold">Retrieval explainability</h2>
              <pre className="overflow-auto rounded-lg bg-canvas p-3 font-mono text-xs">
                {JSON.stringify(retrieval, null, 2)}
              </pre>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
