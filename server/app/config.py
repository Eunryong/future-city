from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"


@dataclass(frozen=True)
class Settings:
    use_enterprise: bool
    gemini_api_key: str | None
    gemini_model: str
    max_gemini_turns: int
    data_dir: Path

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.use_enterprise or self.gemini_api_key)


def _env_truthy(val: str | None) -> bool:
    return (val or "").strip().lower() in ("1", "true", "yes", "on")


def get_settings() -> Settings:
    # Credentials/project settings come strictly from process environment (e.g., uv run --env-file .env).
    raw_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    has_cloud_project = bool((os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip())
    use_enterprise = (
        _env_truthy(os.environ.get("GOOGLE_GENAI_USE_ENTERPRISE"))
        or _env_truthy(os.environ.get("GOOGLE_GENAI_USE_VERTEXAI"))
        or has_cloud_project
    )
    model = (os.environ.get("GEMINI_MODEL") or "gemini-helium").strip()
    max_turns_raw = os.environ.get("MAX_GEMINI_TURNS", "14")
    try:
        max_turns = max(4, min(20, int(max_turns_raw)))
    except ValueError:
        max_turns = 14
    return Settings(
        use_enterprise=use_enterprise,
        gemini_api_key=raw_key if raw_key else None,
        gemini_model=model,
        max_gemini_turns=max_turns,
        data_dir=DATA_DIR,
    )
