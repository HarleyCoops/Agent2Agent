"""LangChain BaseChatModel adapters backed by Gemini CLI and OpenAI Codex CLI subscription logins.

No API keys or vendor Python API SDKs are used. Subprocess environments explicitly strip
`GEMINI_API_KEY`, `GOOGLE_API_KEY`, and `OPENAI_API_KEY` so both CLIs authenticate strictly
against the user's logged-in subscription sessions (`gemini` Google login / `codex login` ChatGPT).
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Type

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, PrivateAttr

from ..config import DEFAULT_GEMINI_MODEL, get_settings

logger = logging.getLogger(__name__)

_JSON_OBJECT_RE = re.compile(r"\{[\s\S]*\}")


class MissingLLMConfigurationError(RuntimeError):
    """Raised when neither Gemini CLI nor OpenAI Codex CLI is available or authenticated."""


class CLIExecutionError(RuntimeError):
    """Raised when a headless CLI subscription invocation fails."""


def extract_text_content(message_or_content: Any) -> str:
    """Normalize string or multimodal/thinking block lists from chat models into plain text."""
    content = (
        message_or_content.content
        if isinstance(message_or_content, BaseMessage)
        else message_or_content
    )
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("type") in {"thinking", "reasoning"}:
                    continue
                if "text" in item and isinstance(item["text"], str):
                    parts.append(item["text"])
        return "\n".join(p.strip() for p in parts if p and p.strip()).strip()
    return str(content).strip()


def format_messages_for_cli(messages: List[BaseMessage]) -> str:
    """Serialize a sequence of LangChain messages into a clear single-shot CLI prompt."""
    sections: List[str] = []
    for msg in messages:
        text = extract_text_content(msg)
        if not text:
            continue
        if msg.type == "system":
            sections.append(f"[SYSTEM INSTRUCTIONS]\n{text}")
        elif msg.type == "human":
            sections.append(f"[USER]\n{text}")
        elif msg.type in {"ai", "assistant"}:
            sections.append(f"[ASSISTANT]\n{text}")
        else:
            sections.append(f"[{msg.type.upper()}]\n{text}")

    sections.append(
        "[RESPONSE REQUIREMENT]\n"
        "Respond directly as the assistant to the latest [USER] message without invoking shell tools."
    )
    return "\n\n".join(sections)


def _subscription_only_env(extra_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Build a subprocess environment stripped of API keys so CLIs use subscription OAuth."""
    env = dict(os.environ)
    for api_key_var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY"):
        env.pop(api_key_var, None)
    if extra_env:
        env.update(extra_env)
    return env


def _parse_gemini_cli_json_output(raw_stdout: str) -> str:
    """Extract the model response string from `gemini -o json` output."""
    stripped = raw_stdout.strip()
    if not stripped:
        return ""

    # Locate JSON object in stdout (skipping any CLI banner lines if present)
    try:
        payload = json.loads(stripped)
        if isinstance(payload, dict) and "response" in payload:
            return str(payload["response"]).strip()
    except json.JSONDecodeError:
        match = _JSON_OBJECT_RE.search(stripped)
        if match:
            try:
                payload = json.loads(match.group(0))
                if isinstance(payload, dict) and "response" in payload:
                    return str(payload["response"]).strip()
            except json.JSONDecodeError:
                pass

    return stripped


class _StructuredCLIMixin:
    """First-class Pydantic structured output support for headless CLI chat models."""

    def with_structured_output(
        self,
        schema: Type[BaseModel],
        **kwargs: Any,
    ) -> Runnable[Any, Any]:
        schema_json = json.dumps(schema.model_json_schema(), indent=2)

        def _invoke_structured(prompt_value: Any) -> BaseModel:
            if hasattr(prompt_value, "to_messages"):
                messages = list(prompt_value.to_messages())
            elif isinstance(prompt_value, list):
                messages = list(prompt_value)
            else:
                from langchain_core.messages import HumanMessage

                messages = [HumanMessage(content=str(prompt_value))]

            from langchain_core.messages import SystemMessage

            schema_instruction = SystemMessage(
                content=(
                    "Return ONLY a single valid JSON object conforming to the following JSON Schema. "
                    "Do not include markdown code fences, commentary, or extra keys. "
                    "Omit optional fields or set them to null if not provided.\n"
                    f"JSON Schema:\n{schema_json}"
                )
            )
            ai_msg = self.invoke([*messages, schema_instruction])  # type: ignore[attr-defined]
            raw_text = extract_text_content(ai_msg)
            match = _JSON_OBJECT_RE.search(raw_text)
            if not match:
                raise ValueError(f"CLI model did not return a JSON object: {raw_text!r}")
            parsed = json.loads(match.group(0))
            cleaned = {k: v for k, v in parsed.items() if v is not None and v != ""}
            return schema.model_validate(cleaned)

        return RunnableLambda(_invoke_structured)


class GeminiCLIChatModel(_StructuredCLIMixin, BaseChatModel):
    """LangChain chat model powered by Google's `gemini` CLI subscription login."""

    cli_path: str
    model: str = DEFAULT_GEMINI_MODEL
    google_cloud_project: Optional[str] = None
    timeout_seconds: float = 90.0

    @property
    def _llm_type(self) -> str:
        return "gemini-cli-subscription"

    def _run_gemini(self, prompt_text: str, model_name: Optional[str]) -> subprocess.CompletedProcess[str]:
        cmd = [
            self.cli_path,
            "Follow the conversation and instructions piped on stdin.",
            "-o",
            "json",
            "-e",
            "none",
        ]
        if model_name and model_name.lower() != "auto":
            cmd.extend(["-m", model_name])

        extra_env: Dict[str, str] = {}
        if self.google_cloud_project:
            extra_env["GOOGLE_CLOUD_PROJECT"] = self.google_cloud_project

        return subprocess.run(
            cmd,
            input=prompt_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_subscription_only_env(extra_env),
            timeout=self.timeout_seconds,
            check=False,
        )

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        prompt_text = format_messages_for_cli(messages)
        proc = self._run_gemini(prompt_text, self.model)

        # If an older local `gemini` CLI binary does not yet map the requested model alias,
        # retry once using the CLI's built-in subscription default model.
        if (
            proc.returncode != 0
            and self.model
            and any(
                token in (proc.stderr or "").lower()
                for token in ("model", "not found", "invalid_argument", "unsupported")
            )
            and "projectidrequirederror" not in (proc.stderr or "").lower()
            and "authenticating" not in (proc.stderr or "").lower()
        ):
            logger.info(
                "Gemini CLI rejected model '%s'; retrying with CLI subscription default model.",
                self.model,
            )
            proc = self._run_gemini(prompt_text, None)

        if proc.returncode != 0:
            stderr_summary = (proc.stderr or proc.stdout or "").strip()
            if "ProjectIdRequiredError" in stderr_summary:
                raise CLIExecutionError(
                    "Gemini CLI Workspace subscription requires GOOGLE_CLOUD_PROJECT to be set "
                    "(or sign in with a personal Google AI Pro/Ultra account via `gemini`). "
                    f"Details: {stderr_summary[:400]}"
                )
            raise CLIExecutionError(
                f"Gemini CLI exited with code {proc.returncode}. "
                "Ensure you are signed in by running `gemini` in your terminal. "
                f"Details: {stderr_summary[:400]}"
            )

        text = _parse_gemini_cli_json_output(proc.stdout)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


class CodexCLIChatModel(_StructuredCLIMixin, BaseChatModel):
    """LangChain chat model powered by OpenAI's `codex` CLI ChatGPT subscription login."""

    cli_path: str
    model: Optional[str] = None
    timeout_seconds: float = 90.0

    @property
    def _llm_type(self) -> str:
        return "openai-codex-cli-subscription"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        prompt_text = format_messages_for_cli(messages)

        tmp_file = tempfile.NamedTemporaryFile(
            mode="w+", suffix=".txt", prefix="a2a_codex_", delete=False, encoding="utf-8"
        )
        output_path = Path(tmp_file.name)
        tmp_file.close()

        try:
            cmd = [
                self.cli_path,
                "exec",
                "--ignore-user-config",
                "--ignore-rules",
                "--disable",
                "plugins",
                "--ephemeral",
                "--skip-git-repo-check",
                "-s",
                "read-only",
                "-o",
                str(output_path),
            ]
            if self.model and self.model.lower() != "auto":
                cmd.extend(["-m", self.model])
            cmd.append("-")

            proc = subprocess.run(
                cmd,
                input=prompt_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=_subscription_only_env(),
                timeout=self.timeout_seconds,
                check=False,
            )

            file_text = (
                output_path.read_text(encoding="utf-8", errors="replace").strip()
                if output_path.exists()
                else ""
            )

            if proc.returncode != 0 and not file_text:
                stderr_summary = (proc.stderr or proc.stdout or "").strip()
                raise CLIExecutionError(
                    f"OpenAI Codex CLI exited with code {proc.returncode}. "
                    "Ensure you are signed in via `codex login`. "
                    f"Details: {stderr_summary[:400]}"
                )

            response_text = file_text or (proc.stdout or "").strip()
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content=response_text))]
            )
        finally:
            try:
                output_path.unlink(missing_ok=True)
            except OSError:
                pass


class FallbackCLIChatModel(_StructuredCLIMixin, BaseChatModel):
    """Tries the primary Gemini 4 CLI subscription first and falls back to OpenAI Codex CLI."""

    primary: BaseChatModel
    fallback: BaseChatModel
    _primary_auth_failed: bool = PrivateAttr(default=False)

    @property
    def _llm_type(self) -> str:
        return "cli-subscription-auto-fallback"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        if not self._primary_auth_failed:
            try:
                return self.primary._generate(
                    messages, stop=stop, run_manager=run_manager, **kwargs
                )
            except Exception as primary_exc:
                err_lower = str(primary_exc).lower()
                if any(
                    tok in err_lower
                    for tok in ("projectidrequirederror", "authenticating", "not found")
                ):
                    self._primary_auth_failed = True
                logger.warning(
                    "Primary Gemini CLI subscription call failed (%s); falling back to OpenAI Codex CLI.",
                    primary_exc,
                )
                try:
                    return self.fallback._generate(
                        messages, stop=stop, run_manager=run_manager, **kwargs
                    )
                except Exception as fallback_exc:
                    raise CLIExecutionError(
                        f"Both CLI subscription providers failed. "
                        f"Gemini CLI error: {primary_exc} | Codex CLI error: {fallback_exc}"
                    ) from fallback_exc

        return self.fallback._generate(
            messages, stop=stop, run_manager=run_manager, **kwargs
        )


def get_chat_model(
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> BaseChatModel:
    """Resolve the active CLI-subscription chat model (`gemini` primary, `codex` secondary)."""
    settings = get_settings()
    resolved_provider = (provider or settings.llm_provider or "auto").strip().lower()

    if resolved_provider in {"gemini", "google", "gemini-cli"}:
        if not settings.gemini_cli_path:
            raise MissingLLMConfigurationError(
                "Gemini CLI (`gemini`) not found on PATH. Install `@google/gemini-cli` "
                "(`npm install -g @google/gemini-cli`) and run `gemini` once to sign in."
            )
        return GeminiCLIChatModel(
            cli_path=settings.gemini_cli_path,
            model=model or settings.gemini_model,
            google_cloud_project=settings.google_cloud_project,
            timeout_seconds=settings.cli_timeout_seconds,
        )

    if resolved_provider in {"openai", "codex", "openai-cli", "codex-cli", "chatgpt"}:
        if not settings.codex_cli_path:
            raise MissingLLMConfigurationError(
                "OpenAI Codex CLI (`codex`) not found on PATH. Install `@openai/codex` "
                "(`npm install -g @openai/codex`) and run `codex login` to sign in with ChatGPT."
            )
        return CodexCLIChatModel(
            cli_path=settings.codex_cli_path,
            model=model if model is not None else settings.openai_model,
            timeout_seconds=settings.cli_timeout_seconds,
        )

    # Auto mode: Gemini 4 CLI is primary; Codex CLI is automatic fallback (or primary if only Codex is installed)
    gemini_model_instance: Optional[BaseChatModel] = None
    codex_model_instance: Optional[BaseChatModel] = None

    if settings.gemini_cli_path:
        gemini_model_instance = GeminiCLIChatModel(
            cli_path=settings.gemini_cli_path,
            model=model or settings.gemini_model,
            google_cloud_project=settings.google_cloud_project,
            timeout_seconds=settings.cli_timeout_seconds,
        )

    if settings.codex_cli_path:
        codex_model_instance = CodexCLIChatModel(
            cli_path=settings.codex_cli_path,
            model=settings.openai_model,
            timeout_seconds=settings.cli_timeout_seconds,
        )

    if gemini_model_instance and codex_model_instance:
        return FallbackCLIChatModel(
            primary=gemini_model_instance,
            fallback=codex_model_instance,
        )
    if gemini_model_instance:
        return gemini_model_instance
    if codex_model_instance:
        return codex_model_instance

    raise MissingLLMConfigurationError(
        "No subscription CLI found on PATH. Install and sign into either:\n"
        "  1. Gemini CLI: `npm install -g @google/gemini-cli` then run `gemini` (Google subscription login)\n"
        "  2. OpenAI Codex CLI: `npm install -g @openai/codex` then run `codex login` (ChatGPT subscription login)"
    )
