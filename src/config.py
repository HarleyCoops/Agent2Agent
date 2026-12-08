"""Centralized configuration and environment loading for the A2A LangGraph service."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
DEFAULT_GEMINI_IMAGE_MODEL = "gemini-3.1-flash-image"
DEFAULT_OPENAI_MODEL = "gpt-6.2-sol"

_PLACEHOLDER_PREFIXES = ("your_", "<your", "changeme", "replace_me", "xxx")


def load_environment() -> None:
    """Load environment variables from root .env (or legacy a2a_langgraph_demo/.env fallback)."""
    root_env = REPO_ROOT / ".env"
    legacy_env = REPO_ROOT / "a2a_langgraph_demo" / ".env"

    if root_env.exists():
        load_dotenv(dotenv_path=root_env, override=False)
    elif legacy_env.exists():
        load_dotenv(dotenv_path=legacy_env, override=False)
    else:
        load_dotenv(override=False)


def clean_api_key(raw_value: Optional[str]) -> Optional[str]:
    """Return a stripped API key, ignoring empty strings and template placeholders."""
    if not raw_value:
        return None
    cleaned = raw_value.strip()
    if not cleaned:
        return None
    lower = cleaned.lower()
    if lower.startswith(_PLACEHOLDER_PREFIXES) or lower.endswith("_here"):
        return None
    return cleaned


@dataclass(frozen=True)
class AppSettings:
    """Resolved runtime settings for the A2A server, client, and LangGraph agent."""

    llm_provider: Optional[str]
    gemini_api_key: Optional[str]
    gemini_model: str
    openai_api_key: Optional[str]
    openai_model: str
    server_host: str
    server_port: int
    agent_name: str
    agent_version: str
    agent_description: str
    enable_live_tools: bool

    @property
    def agent_url(self) -> str:
        return f"http://{self.server_host}:{self.server_port}"


def get_settings() -> AppSettings:
    """Read current environment variables into an AppSettings snapshot."""
    load_environment()

    gemini_key = clean_api_key(os.getenv("GEMINI_API_KEY")) or clean_api_key(
        os.getenv("GOOGLE_API_KEY")
    )
    openai_key = clean_api_key(os.getenv("OPENAI_API_KEY"))

    raw_provider = (os.getenv("LLM_PROVIDER") or "").strip().lower() or None
    if raw_provider in {"gemini", "google", "google_genai"}:
        provider: Optional[str] = "google"
    elif raw_provider == "openai":
        provider = "openai"
    elif gemini_key:
        provider = "google"
    elif openai_key:
        provider = "openai"
    else:
        provider = None

    return AppSettings(
        llm_provider=provider,
        gemini_api_key=gemini_key,
        gemini_model=(os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip(),
        openai_api_key=openai_key,
        openai_model=(os.getenv("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip(),
        server_host=(os.getenv("SERVER_HOST") or "localhost").strip(),
        server_port=int((os.getenv("SERVER_PORT") or "10000").strip()),
        agent_name=(os.getenv("AGENT_NAME") or "LangGraph A2A Agent").strip(),
        agent_version=(os.getenv("AGENT_VERSION") or "2.0.0").strip(),
        agent_description=(
            os.getenv("AGENT_DESCRIPTION")
            or "Stateful Agent2Agent (A2A) protocol server powered by LangGraph and FastAPI"
        ).strip(),
        enable_live_tools=(os.getenv("ENABLE_LIVE_TOOLS", "true").strip().lower() != "false"),
    )
