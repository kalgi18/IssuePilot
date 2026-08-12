"""Prompt loading helpers."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_PROMPTS_ROOT = Path(__file__).resolve().parents[3] / "prompts"


@lru_cache
def load_prompt(name: str) -> str:
    path = _PROMPTS_ROOT / name
    if not path.exists():
        # Fallback for installed package layouts
        alt = Path.cwd() / "prompts" / name
        path = alt if alt.exists() else path
    return path.read_text(encoding="utf-8")


def render_prompt(name: str, **kwargs: str) -> str:
    template = load_prompt(name)
    out = template
    for key, value in kwargs.items():
        out = out.replace("{{" + key + "}}", value)
    return out
