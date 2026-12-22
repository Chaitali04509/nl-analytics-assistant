"""Runtime configuration, read from environment variables (and .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so the project has no extra dependency for it."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if value and key not in os.environ:
            os.environ[key] = value


_load_dotenv(REPO_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    backend: str = field(default_factory=lambda: os.getenv("NLQA_BACKEND", "duckdb"))
    duckdb_path: Path = field(
        default_factory=lambda: REPO_ROOT / os.getenv("NLQA_DUCKDB_PATH", "data/synthea.duckdb")
    )
    model: str = field(default_factory=lambda: os.getenv("NLQA_MODEL", "claude-opus-5-6"))
    effort: str = field(default_factory=lambda: os.getenv("NLQA_EFFORT", "medium"))
    review_threshold: float = field(
        default_factory=lambda: float(os.getenv("NLQA_REVIEW_THRESHOLD", "0.7"))
    )
    max_rows: int = field(default_factory=lambda: int(os.getenv("NLQA_MAX_ROWS", "1000")))
    dictionary_path: Path = REPO_ROOT / "config" / "data_dictionary.yaml"
    log_dir: Path = REPO_ROOT / "logs"
    retrieval_k: int = 8


def get_settings() -> Settings:
    return Settings()
