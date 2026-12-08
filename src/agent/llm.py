"""Lazy LLM factory and message extraction helpers supporting Gemini 3/4 and OpenAI GPT-6."""

from __future__ import annotations

from typing import Any, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from ..config import get_settings


class MissingLLMConfigurationError(RuntimeError):
    """Raised when an LLM call is attempted without a valid API key configured."""


def get_chat_model(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.0,
) -> BaseChatModel:
    """Instantiate the configured LangChain chat model lazily on demand."""
    settings = get_settings()
    resolved_provider = (provider or settings.llm_provider or "").strip().lower()

    if resolved_provider in {"google", "gemini"}:
        if not settings.gemini_api_key:
            raise MissingLLMConfigurationError(
                "Gemini provider selected, but neither GEMINI_API_KEY nor GOOGLE_API_KEY is set."
            )
        return ChatGoogleGenerativeAI(
            model=model or settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=temperature,
        )

    if resolved_provider == "openai":
        if not settings.openai_api_key:
            raise MissingLLMConfigurationError(
                "OpenAI provider selected, but OPENAI_API_KEY is not set."
            )
        return ChatOpenAI(
            model=model or settings.openai_model,
            api_key=settings.openai_api_key,
            temperature=temperature,
        )

    raise MissingLLMConfigurationError(
        "No valid LLM API key found. Set GEMINI_API_KEY (or GOOGLE_API_KEY) for Gemini "
        f"(default model: {settings.gemini_model}) or OPENAI_API_KEY for OpenAI "
        f"(default model: {settings.openai_model})."
    )


def extract_text_content(message_or_content: Any) -> str:
    """Normalize string or multimodal/thinking block lists from modern chat models into plain text."""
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
                # Ignore internal thinking blocks if present; collect text blocks
                if item.get("type") in {"thinking", "reasoning"}:
                    continue
                if "text" in item and isinstance(item["text"], str):
                    parts.append(item["text"])
        return "\n".join(p.strip() for p in parts if p and p.strip()).strip()
    return str(content).strip()
