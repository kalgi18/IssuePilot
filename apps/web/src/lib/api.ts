const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type HealthResponse = {
  status: "ok" | "degraded" | "unavailable";
  app: string;
  version: string;
  components: Array<{
    name: string;
    status: "ok" | "degraded" | "unavailable";
    detail?: string | null;
  }>;
};

export type Repository = {
  id: number;
  owner: string;
  name: string;
  url: string;
  index_status: string;
  index_progress?: Record<string, unknown> | null;
};

export type Analysis = {
  id: number;
  repository_id: number;
  issue_id: number;
  status: string;
  ui_mode: string;
  progress: Array<{ step?: string; message?: string } | unknown>;
  commit_sha?: string | null;
  llm_model?: string | null;
  error_message?: string | null;
  created_at?: string | null;
  completed_at?: string | null;
};

export type ModelsResponse = {
  provider: string;
  ollama_reachable: boolean;
  models: Array<{ name: string; size?: string | null }>;
  recommended?: string | null;
  hardware_profile: string;
};

export type ImplementationPlan = {
  issue_summary?: string;
  root_cause_or_required_behavior?: string;
  repository_areas?: string[];
  relevant_files?: Array<{
    file_path: string;
    symbol?: string | null;
    start_line: number;
    end_line: number;
    relevance_reason: string;
    confidence: number;
  }>;
  steps?: Array<{
    order: number;
    title: string;
    file_path: string;
    symbol?: string | null;
    start_line?: number | null;
    end_line?: number | null;
    change_summary: string;
    reasoning: string;
    evidence: string;
    confidence: number;
  }>;
  tests_to_update?: Array<{ kind: string; file_path?: string | null; description: string }>;
  tests_to_add?: Array<{ kind: string; file_path?: string | null; description: string }>;
  risks?: Array<{ description: string; severity: string; mitigation?: string | null }>;
  edge_cases?: Array<{ description: string }>;
  commands_to_run?: string[];
  unknowns?: string[];
  overall_confidence?: number;
  confidence_notes?: string;
  implementation_strategy?: string;
  similar_implementations?: Array<{ file_path: string; why_similar: string }>;
  dependency_notes?: string[];
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  models: () => request<ModelsResponse>("/api/models"),
  listRepositories: () => request<Repository[]>("/api/repositories"),
  listAnalyses: () => request<Analysis[]>("/api/analyses"),
  getAnalysis: (id: number) => request<Analysis>(`/api/analyses/${id}`),
  getPlan: (id: number) =>
    request<{
      analysis_id: number;
      status: string;
      plan: ImplementationPlan | null;
      overall_confidence?: number | null;
    }>(`/api/analyses/${id}/plan`),
  getRetrieval: (id: number) =>
    request<{ analysis_id: number; trace: unknown }>(`/api/analyses/${id}/retrieval`),
  getAnalysisGraph: (id: number) =>
    request<{ nodes: unknown[]; edges: unknown[] }>(`/api/analyses/${id}/graph`),
  getIssue: (id: number) =>
    request<{
      number: number;
      title: string;
      body?: string | null;
      labels: unknown[];
      state?: string | null;
      html_url?: string | null;
    }>(`/api/analyses/${id}/issue`),
  analyze: (body: {
    repository_url: string;
    issue: string;
    ui_mode: "beginner" | "advanced";
  }) =>
    request<Analysis>("/api/issues/analyze", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
