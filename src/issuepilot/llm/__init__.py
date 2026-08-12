"""LLM provider abstractions — Ollama by default, no paid API required."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Protocol, TypeVar, runtime_checkable

import httpx
from pydantic import BaseModel, ValidationError
from tenacity import retry, stop_after_attempt, wait_exponential

from issuepilot.config import Settings, get_settings
from issuepilot.llm.prompts import load_prompt

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


@runtime_checkable
class LLMProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    async def generate_structured(
        self,
        *,
        schema: type[T],
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.1,
    ) -> T: ...


class LLMError(Exception):
    pass


def _extract_json(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


class OllamaProvider:
    def __init__(
        self,
        *,
        model: str,
        base_url: str = "http://localhost:11434",
        timeout: float = 180.0,
    ):
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    @property
    def model_name(self) -> str:
        return self._model

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
    async def _chat(self, messages: list[dict[str, str]], temperature: float) -> str:
        payload = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            "format": "json",
            "options": {"temperature": temperature},
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(f"{self._base_url}/api/chat", json=payload)
            if resp.status_code >= 400:
                raise LLMError(f"Ollama error HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            content = (data.get("message") or {}).get("content") or ""
            if not content:
                raise LLMError("Ollama returned empty content")
            return content

    async def generate_structured(
        self,
        *,
        schema: type[T],
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.1,
    ) -> T:
        system = system_prompt or load_prompt("system_grounding.txt")
        schema_hint = (
            f"Respond with JSON matching this schema fields: "
            f"{list(schema.model_json_schema().get('properties', {}).keys())}"
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"{user_prompt}\n\n{schema_hint}"},
        ]
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                raw = await self._chat(messages, temperature)
                data = _extract_json(raw)
                return schema.model_validate(data)
            except (LLMError, ValidationError, json.JSONDecodeError) as exc:
                last_error = exc
                logger.warning("Structured LLM attempt %s failed: %s", attempt + 1, exc)
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Your previous response was invalid. "
                            f"Error: {exc}. Return ONLY corrected JSON."
                        ),
                    }
                )
        raise LLMError(f"Failed to produce valid structured output: {last_error}")


class HeuristicLLMProvider:
    """Offline fallback when Ollama is unavailable — deterministic, evidence-only."""

    def __init__(self, model_name: str = "heuristic"):
        self._model = model_name

    @property
    def model_name(self) -> str:
        return self._model

    async def generate_structured(
        self,
        *,
        schema: type[T],
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.1,
    ) -> T:
        from issuepilot.planning.schemas import ImplementationPlan, IssueAnalysis

        if schema is IssueAnalysis:
            queries = []
            for line in user_prompt.splitlines():
                line = line.strip("-• ").strip()
                if 3 < len(line) < 80:
                    queries.append(line[:80])
                if len(queries) >= 5:
                    break
            title_match = re.search(r"ISSUE TITLE:\n(.*)", user_prompt)
            title = (title_match.group(1).strip() if title_match else "Issue")[:200]
            return schema.model_validate(
                {
                    "issue_type": "unknown",
                    "summary": title,
                    "current_behavior": None,
                    "expected_behavior": None,
                    "acceptance_criteria": [],
                    "mentioned_files": re.findall(
                        r"[\w./-]+\.(?:py|ts|tsx|js|go|rs|java)", user_prompt
                    )[:10],
                    "mentioned_symbols": re.findall(
                        r"\b[A-Z][A-Za-z0-9_]{2,}\b|\b[a-z_][a-z0-9_]{3,}\(", user_prompt
                    )[:10],
                    "error_strings": [],
                    "technical_concepts": [],
                    "search_queries": queries[:8] or [title],
                    "confidence": 0.35,
                }
            )

        if schema is ImplementationPlan:
            # Extract evidence file paths from the prompt when present.
            files = re.findall(r"FILE:\s*(\S+)", user_prompt)
            steps = []
            relevant = []
            for i, path in enumerate(files[:5], start=1):
                relevant.append(
                    {
                        "file_path": path,
                        "symbol": None,
                        "start_line": 1,
                        "end_line": 1,
                        "relevance_reason": "Retrieved by hybrid search",
                        "confidence": 0.4,
                    }
                )
                steps.append(
                    {
                        "order": i,
                        "title": f"Inspect and update {path}",
                        "file_path": path,
                        "symbol": None,
                        "start_line": 1,
                        "end_line": 1,
                        "change_summary": "Review retrieved evidence and implement the issue requirement.",
                        "reasoning": "This file was retrieved as relevant evidence for the issue.",
                        "evidence": f"Retrieved chunk for {path}",
                        "confidence": 0.4,
                    }
                )
            return schema.model_validate(
                {
                    "issue_summary": "Heuristic plan generated because no local LLM was available.",
                    "root_cause_or_required_behavior": "See issue text; verify against repository evidence.",
                    "repository_areas": list({p.split("/")[0] for p in files})[:5],
                    "relevant_files": relevant,
                    "relevant_symbols": [],
                    "similar_implementations": [],
                    "dependency_notes": [],
                    "implementation_strategy": (
                        "Use the retrieved files as a starting point. "
                        "Install Ollama for higher-quality planning."
                    ),
                    "steps": steps,
                    "tests_to_update": [],
                    "tests_to_add": [
                        {
                            "kind": "suggested",
                            "file_path": None,
                            "description": "Add regression coverage for the reported behavior.",
                            "related_symbol": None,
                            "confidence": 0.3,
                        }
                    ],
                    "edge_cases": [],
                    "risks": [
                        {
                            "description": "Plan generated without an LLM — verify all steps manually.",
                            "severity": "high",
                            "mitigation": "Start Ollama and re-run analysis.",
                        }
                    ],
                    "commands_to_run": ["pytest", "npm test"],
                    "expected_result": "Issue requirements satisfied with tests passing.",
                    "unknowns": ["Local LLM unavailable; plan is retrieval-grounded heuristic only."],
                    "overall_confidence": 0.3,
                    "confidence_notes": "Heuristic fallback confidence.",
                }
            )

        raise LLMError(f"Heuristic provider cannot handle schema {schema}")


async def detect_ollama_model(settings: Settings | None = None) -> str | None:
    cfg = settings or get_settings()
    preferred = [
        "qwen2.5-coder:7b",
        "qwen2.5-coder:3b",
        "llama3.1:8b",
        "llama3.2:3b",
        "mistral:7b",
        "phi3:mini",
    ]
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{cfg.ollama_base_url.rstrip('/')}/api/tags")
            if resp.status_code != 200:
                return None
            names = [
                (m.get("name") or m.get("model") or "")
                for m in resp.json().get("models", [])
            ]
    except Exception:
        return None
    if cfg.llm_model and cfg.llm_model != "auto":
        return cfg.llm_model if cfg.llm_model in names or any(
            n.startswith(cfg.llm_model.split(":")[0]) for n in names
        ) else cfg.llm_model
    for pref in preferred:
        if pref in names:
            return pref
        base = pref.split(":")[0]
        for name in names:
            if name == base or name.startswith(base + ":"):
                return name
    return names[0] if names else None


async def create_llm_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    model = await detect_ollama_model(cfg)
    if model:
        return OllamaProvider(model=model, base_url=cfg.ollama_base_url)
    logger.warning("Ollama unavailable — using heuristic LLM fallback")
    return HeuristicLLMProvider()
