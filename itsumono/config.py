"""Settings, read once from the environment (and a local .env file if present)."""

from __future__ import annotations

import datetime
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader: KEY=VALUE lines, no interpolation. Real env wins."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


def _parse_time(text: str) -> datetime.time:
    return datetime.time.fromisoformat(text)


@dataclass(frozen=True)
class Settings:
    nebius_api_key: str
    nebius_base_url: str
    reader_a: str
    reader_b: str
    text_model: str
    embed_model: str
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str
    neo4j_database: str
    graph: str  # "neo4j" or "memory"
    llm: str  # "nebius", "foundry" or "fake"
    cutoff: datetime.time
    read_timeout_s: int
    default_clerk: str
    public_base_url: str
    read_cache_dir: str  # scripts only
    foundry_endpoint: str = ""
    foundry_key: str = ""
    foundry_deployment: str = ""


def load_settings(env_file: Path | None = ROOT / ".env") -> Settings:
    if env_file and not os.getenv("ITSUMONO_NO_DOTENV"):
        _load_dotenv(env_file)
    key = _env("NEBIUS_API_KEY")
    uri = _env("NEO4J_URI")
    return Settings(
        nebius_api_key=key,
        nebius_base_url=_env("NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1/") or "https://api.tokenfactory.nebius.com/v1/",
        reader_a=_env("READER_A_MODEL") or "Qwen/Qwen3.8-27B",
        reader_b=_env("READER_B_MODEL") or "nvidia/Nemotron-3.5-Super-VL",
        text_model=_env("TEXT_MODEL") or "nvidia/Nemotron-3_5-Lightning",
        embed_model=_env("EMBED_MODEL") or "Qwen/Qwen3-Embedding-8B",
        neo4j_uri=uri,
        neo4j_user=_env("NEO4J_USERNAME") or "neo4j",
        neo4j_password=_env("NEO4J_PASSWORD"),
        neo4j_database=_env("NEO4J_DATABASE") or "neo4j",
        graph=_env("ITSUMONO_GRAPH") or ("neo4j" if uri else "memory"),
        llm=_env("ITSUMONO_LLM") or ("nebius" if key else "fake"),
        cutoff=_parse_time(_env("CUTOFF") or "10:00"),
        read_timeout_s=int(_env("READ_TIMEOUT_S") or 25),
        default_clerk=_env("DEFAULT_CLERK") or "田中",
        public_base_url=_env("PUBLIC_BASE_URL") or "http://localhost:8500",
        read_cache_dir=_env("READ_CACHE_DIR"),
        foundry_endpoint=_env("AZURE_AI_ENDPOINT"),
        foundry_key=_env("AZURE_AI_API_KEY"),
        foundry_deployment=_env("MODEL_DEPLOYMENT"),
    )
