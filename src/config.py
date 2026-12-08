"""Centralized configuration for CLI-subscription LLM execution and A2A server settings."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"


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


def resolve_cli_executable(
    explicit_path: Optional[str],
    candidates: Iterable[str],
) -> Optional[str]:
    """Locate an installed CLI binary across Windows (.cmd/.exe) and POSIX environments."""
    if explicit_path and explicit_path.strip():
        candidate = explicit_path.strip()
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
        if Path(candidate).is_file():
            return str(Path(candidate).resolve())
        return None

    for name in candidates:
        resolved = shutil.which(name)
        if resolved:
            return resolved
    return None


def find_gemini_cli(explicit_path: Optional[str] = None) -> Optional[str]:
    """Locate the Gemini CLI executable (`gemini`)."""
    candidates = ("gemini.cmd", "gemini.exe", "gemini") if os.name == "nt" else ("gemini",)
    return resolve_cli_executable(explicit_path, candidates)


def find_codex_cli(explicit_path: Optional[str] = None) -> Optional[str]:
    """Locate the OpenAI Codex CLI executable (`codex`)."""
    candidates = ("codex.cmd", "codex.exe", "codex") if os.name == "nt" else ("codex",)
    return resolve_cli_executable(explicit_path, candidates)


@dataclass(frozen=True)
class AppSettings:
    """Resolved runtime settings using Gemini CLI and OpenAI Codex CLI subscription logins."""

    llm_provider: str
    gemini_cli_path: Optional[str]
    gemini_model: str
    google_cloud_project: Optional[str]
    codex_cli_path: Optional[str]
    openai_model: Optional[str]
    cli_timeout_seconds: float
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

    gemini_cli = find_gemini_cli(os.getenv("GEMINI_CLI_PATH"))
    codex_cli = find_codex_cli(os.getenv("CODEX_CLI_PATH"))

    raw_provider = (os.getenv("LLM_PROVIDER") or "auto").strip().lower()
    if raw_provider in {"gemini", "google", "gemini-cli"}:
        provider = "gemini"
    elif raw_provider in {"openai", "codex", "openai-cli", "codex-cli", "chatgpt"}:
        provider = "openai"
    else:
        provider = "auto"

    raw_openai_model = (
        os.getenv("OPENAI_MODEL") or os.getenv("CODEX_MODEL") or ""
    ).strip() or None

    gcp_project = (
        os.getenv("GOOGLE_CLOUD_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT_ID") or ""
    ).strip() or None

    return AppSettings(
        llm_provider=provider,
        gemini_cli_path=gemini_cli,
        gemini_model=(os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip(),
        google_cloud_project=gcp_project,
        codex_cli_path=codex_cli,
        openai_model=raw_openai_model,
        cli_timeout_seconds=float((os.getenv("LLM_CLI_TIMEOUT") or "90").strip()),
        server_host=(os.getenv("SERVER_HOST") or "localhost").strip(),
        server_port=int((os.getenv("SERVER_PORT") or "10000").strip()),
        agent_name=(os.getenv("AGENT_NAME") or "LangGraph A2A Agent").strip(),
        agent_version=(os.getenv("AGENT_VERSION") or "2.1.0").strip(),
        agent_description=(
            os.getenv("AGENT_DESCRIPTION")
            or "Stateful Agent2Agent (A2A) server powered by LangGraph and CLI subscription logins"
        ).strip(),
        enable_live_tools=(os.getenv("ENABLE_LIVE_TOOLS", "true").strip().lower() != "false"),
    )
