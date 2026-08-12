"use client";

import { useEffect, useState } from "react";
import { api, type HealthResponse, type ModelsResponse } from "@/lib/api";
import { cn } from "@/lib/utils";

function StatusDot({ status }: { status: string }) {
  const color =
    status === "ok" ? "bg-ok" : status === "degraded" ? "bg-warn" : "bg-bad";
  return <span className={cn("inline-block h-2 w-2 rounded-full", color)} />;
}

export function SystemStatus() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [h, m] = await Promise.all([api.health(), api.models()]);
        if (!cancelled) {
          setHealth(h);
          setModels(m);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "API unreachable");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="panel p-5">
      <h2 className="text-sm font-semibold tracking-wide text-ink">System status</h2>
      <p className="mt-1 text-sm text-ink-muted">
        Local services only — no paid API required.
      </p>

      {error ? (
        <p className="mt-4 rounded-lg border border-bad/30 bg-bad/10 px-3 py-2 text-sm text-bad">
          Cannot reach API at{" "}
          <code className="font-mono">{process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}</code>
          . Start the backend with <code className="font-mono">make api</code>.
        </p>
      ) : (
        <ul className="mt-4 space-y-3">
          {(health?.components ?? []).map((c) => (
            <li key={c.name} className="flex items-start gap-3 text-sm">
              <StatusDot status={c.status} />
              <div>
                <div className="font-medium capitalize">{c.name}</div>
                <div className="text-ink-muted">{c.detail ?? c.status}</div>
              </div>
            </li>
          ))}
          {models && (
            <li className="flex items-start gap-3 text-sm">
              <StatusDot status={models.ollama_reachable ? "ok" : "unavailable"} />
              <div>
                <div className="font-medium">Models</div>
                <div className="text-ink-muted">
                  {models.ollama_reachable
                    ? `${models.models.length} local model(s)${
                        models.recommended ? ` · recommended: ${models.recommended}` : ""
                      }`
                    : "Install Ollama and pull a coding model (e.g. qwen2.5-coder:3b)"}
                </div>
              </div>
            </li>
          )}
        </ul>
      )}
    </section>
  );
}
