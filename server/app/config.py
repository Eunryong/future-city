from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None
    gemini_model: str
    max_gemini_turns: int
    data_dir: Path


def get_settings() -> Settings:
    # Security rule: API key is read strictly from server environment variables only.
    raw_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    model = (os.environ.get("GEMINI_MODEL") or "gemini-helium").strip()
    max_turns_raw = os.environ.get("MAX_GEMINI_TURNS", "8")
    try:
        max_turns = max(3, min(15, int(max_turns_raw)))
    except ValueError:
        max_turns = 8
    return Settings(
        gemini_api_key=raw_key if raw_key else None,
        gemini_model=model,
        max_gemini_turns=max_turns,
        data_dir=DATA_DIR,
    )
