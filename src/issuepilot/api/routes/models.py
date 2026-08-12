"""Local model discovery (Ollama)."""

from __future__ import annotations

import httpx
from fastapi import APIRouter

from issuepilot.config import get_settings
from issuepilot.schemas import ModelInfo, ModelsResponse

router = APIRouter()

# Preferred coding/instruct models when LLM_MODEL=auto (first match wins).
_PREFERRED = [
    "qwen2.5-coder:7b",
    "qwen2.5-coder:3b",
    "deepseek-coder-v2:16b",
    "codellama:7b",
    "llama3.1:8b",
    "llama3.2:3b",
    "mistral:7b",
    "phi3:mini",
]


@router.get("/models", response_model=ModelsResponse)
async def list_models() -> ModelsResponse:
    settings = get_settings()
    models: list[ModelInfo] = []
    reachable = False
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            if resp.status_code == 200:
                reachable = True
                for item in resp.json().get("models", []):
                    name = item.get("name") or item.get("model") or "unknown"
                    size = None
                    if "size" in item:
                        size = str(item["size"])
                    models.append(ModelInfo(name=name, size=size, family=None))
    except Exception:
        reachable = False

    recommended = None
    names = {m.name for m in models}
    # Exact preferred match, then prefix match (tags like :latest).
    for pref in _PREFERRED:
        if pref in names:
            recommended = pref
            break
        base = pref.split(":")[0]
        for name in names:
            if name == base or name.startswith(base + ":"):
                recommended = name
                break
        if recommended:
            break
    if recommended is None and models:
        recommended = models[0].name

    return ModelsResponse(
        provider=settings.llm_provider,
        ollama_reachable=reachable,
        models=models,
        recommended=recommended,
        hardware_profile=settings.hardware_profile,
    )
