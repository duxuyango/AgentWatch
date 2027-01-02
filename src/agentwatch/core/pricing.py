from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from .config import get_project_root, get_resource_root


_TIER_SUFFIX_RE = re.compile(r"-(?:xhigh|high|medium|low|minimal|lite|thinking)$", re.IGNORECASE)


def normalize_model_name(raw_model: str) -> str:
    """Normalize verbose variant suffixes for clean attribution display."""
    if not raw_model:
        return "unknown"
    name = raw_model.strip()
    if "/" in name:
        name = name.rsplit("/", 1)[-1]
    cleaned = _TIER_SUFFIX_RE.sub("", name)
    return cleaned or name


DEFAULT_CONTEXT_WINDOWS: dict[str, int] = {
    "gemini-4": 1_000_000,
    "gemini-2.5": 1_000_000,
    "gemini-": 1_000_000,
    "claude-opus-5": 1_000_000,
    "claude-sonnet-5": 1_000_000,
    "claude-": 200_000,
    "gpt-6.1": 512_000,
    "gpt-6.2": 272_000,
    "gpt-6.3": 272_000,
    "gpt-5": 272_000,
    "gpt-4": 128_000,
    "o3": 200_000,
    "o4": 200_000,
    "deepseek-v4": 160_000,
    "deepseek-": 131_072,
}


class PricingEngine:
    """Estimates USD spend, cache savings, and model context limits from pricing.yaml."""

    def __init__(self, pricing_path: Path | None = None) -> None:
        if pricing_path is not None:
            self.pricing_path = pricing_path
        else:
            user_pricing = get_project_root() / "pricing.yaml"
            bundled_pricing = get_resource_root() / "pricing.yaml"
            self.pricing_path = user_pricing if user_pricing.exists() else (bundled_pricing if bundled_pricing.exists() else user_pricing)
        self._models: dict[str, dict[str, float]] = {}
        self._context_windows: dict[str, int] = dict(DEFAULT_CONTEXT_WINDOWS)
        self._default: dict[str, float] = {
            "input": 1.0,
            "output": 5.0,
            "cache_read": 0.1,
            "cache_write": 1.0,
        }
        self.reload()

    def reload(self) -> None:
        self._context_windows = dict(DEFAULT_CONTEXT_WINDOWS)
        if not self.pricing_path.exists():
            return
        try:
            raw: dict[str, Any] = yaml.safe_load(self.pricing_path.read_text(encoding="utf-8")) or {}
            models = raw.get("models") or {}
            self._models = {
                k.lower(): {
                    "input": float(v.get("input", 1.0)),
                    "output": float(v.get("output", 5.0)),
                    "cache_read": float(v.get("cache_read", 0.1)),
                    "cache_write": float(v.get("cache_write", v.get("input", 1.0))),
                }
                for k, v in models.items()
                if isinstance(v, dict)
            }
            for k, v in models.items():
                if isinstance(v, dict) and v.get("context_window"):
                    self._context_windows[k.lower()] = int(v["context_window"])
            if isinstance(raw.get("context_windows"), dict):
                for k, v in raw["context_windows"].items():
                    if v:
                        self._context_windows[str(k).lower()] = int(v)
            if isinstance(raw.get("default"), dict):
                d = raw["default"]
                self._default = {
                    "input": float(d.get("input", 1.0)),
                    "output": float(d.get("output", 5.0)),
                    "cache_read": float(d.get("cache_read", 0.1)),
                    "cache_write": float(d.get("cache_write", 1.0)),
                }
        except Exception:
            pass

    def get_context_limit(self, model: str) -> int:
        norm = normalize_model_name(model).lower()
        raw_l = (model or "").lower()
        best_key = ""
        for key in self._context_windows:
            if (raw_l.startswith(key) or norm.startswith(key) or key in raw_l) and len(key) > len(best_key):
                best_key = key
        return self._context_windows.get(best_key, 200_000)

    def get_rates(self, model: str) -> dict[str, float]:
        norm = normalize_model_name(model).lower()
        raw_l = (model or "").lower()
        best_key = ""
        for key in self._models:
            if (raw_l.startswith(key) or norm.startswith(key) or key in raw_l) and len(key) > len(best_key):
                best_key = key
        return self._models.get(best_key, self._default)

    def estimate_cost(
        self,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
    ) -> float:
        rates = self.get_rates(model)
        cost = (
            max(0, input_tokens) * rates["input"]
            + max(0, output_tokens) * rates["output"]
            + max(0, cache_read_tokens) * rates["cache_read"]
            + max(0, cache_write_tokens) * rates["cache_write"]
        ) / 1_000_000.0
        return round(cost, 6)

    def estimate_cache_savings(self, model: str, cache_read_tokens: int) -> float:
        if cache_read_tokens <= 0:
            return 0.0
        rates = self.get_rates(model)
        saved_per_m = max(0.0, rates["input"] - rates["cache_read"])
        return round((cache_read_tokens * saved_per_m) / 1_000_000.0, 6)
