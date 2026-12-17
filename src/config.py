"""Read settings from environment variables. This is the only place that reads them.

Secrets are kept out of repr() so printing or logging the settings never shows them, and
their values are handed to src/masking.py so they are masked in model input and logs.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from dotenv import load_dotenv

from src.masking import remember_secret

SECRETS = ["NEO4J_PASSWORD", "LLM_API_KEY", "GITHUB_TOKEN", "GITHUB_WRITE_TOKEN",
           "APPROVAL_SECRET", "LANGSMITH_API_KEY"]  # masked wherever they appear
REQUIRED = ["NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "QDRANT_URL"]


class MissingSettingError(Exception):
    """A required environment variable is missing or empty."""


@dataclass(frozen=True)
class Settings:
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str = field(repr=False)
    qdrant_url: str
    llm_provider: str
    llm_model: str
    summary_model: str
    embedding_model: str
    llm_api_key: str = field(repr=False)
    github_token: str = field(repr=False)
    github_write_token: str = field(repr=False)
    approval_secret: str = field(repr=False)
    target_repo: str
    ollama_url: str
    langsmith_api_key: str = field(repr=False)
    langsmith_project: str
    llm_context: int = 16384  # tokens the model sees; Ollama's default is only 4096
    api_host: str = "127.0.0.1"  # 0.0.0.0 only inside a container (docker compose)


def _read(env: Mapping[str, str], name: str) -> str:
    return env.get(name, "").strip()


def _check_required(env: Mapping[str, str]) -> None:
    missing = [name for name in REQUIRED if not _read(env, name)]
    if missing:
        raise MissingSettingError(f"Set these in .env: {', '.join(missing)}")


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build Settings from env. With no argument, load .env and use os.environ."""
    if env is None:
        load_dotenv()
        env = os.environ
    _check_required(env)
    for name in SECRETS:
        remember_secret(_read(env, name))
    return Settings(
        neo4j_uri=_read(env, "NEO4J_URI"),
        neo4j_user=_read(env, "NEO4J_USER"),
        neo4j_password=_read(env, "NEO4J_PASSWORD"),
        qdrant_url=_read(env, "QDRANT_URL"),
        llm_provider=_read(env, "LLM_PROVIDER"),
        llm_model=_read(env, "LLM_MODEL"),
        summary_model=_read(env, "SUMMARY_MODEL"),
        embedding_model=_read(env, "EMBEDDING_MODEL"),
        llm_api_key=_read(env, "LLM_API_KEY"),
        github_token=_read(env, "GITHUB_TOKEN"),
        github_write_token=_read(env, "GITHUB_WRITE_TOKEN"),
        approval_secret=_read(env, "APPROVAL_SECRET"),
        target_repo=_read(env, "TARGET_REPO"),
        ollama_url=_read(env, "OLLAMA_URL") or "http://localhost:11434",
        langsmith_api_key=_read(env, "LANGSMITH_API_KEY"),
        langsmith_project=_read(env, "LANGSMITH_PROJECT") or "codegraph",
        llm_context=int(_read(env, "LLM_CONTEXT") or 16384),
        api_host=_read(env, "API_HOST") or "127.0.0.1",
    )
