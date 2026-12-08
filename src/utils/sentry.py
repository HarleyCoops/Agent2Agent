"""Optional Sentry integration compatible with sentry-sdk v2 and v3."""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional

import sentry_sdk
from sentry_sdk import consts as sentry_consts

from ..config import load_environment

logger = logging.getLogger(__name__)


def initialize_sentry() -> bool:
    """Initialize Sentry SDK when a valid SENTRY_DSN is configured."""
    load_environment()
    dsn = (os.getenv("SENTRY_DSN") or "").strip()
    if not dsn or dsn.startswith("your_"):
        return False

    supported_options = set(getattr(sentry_consts, "DEFAULT_OPTIONS", {}).keys())
    traces_sample_rate = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.2"))
    profile_rate = float(
        os.getenv(
            "SENTRY_PROFILE_SESSION_SAMPLE_RATE",
            os.getenv("SENTRY_PROFILES_SAMPLE_RATE", "0.0"),
        )
    )

    init_kwargs: Dict[str, Any] = {
        "dsn": dsn,
        "traces_sample_rate": traces_sample_rate,
        "release": os.getenv("AGENT_VERSION", "2.0.0"),
        "environment": os.getenv("ENVIRONMENT", "development"),
    }

    if "profile_session_sample_rate" in supported_options:
        init_kwargs["profile_session_sample_rate"] = profile_rate
    elif "profiles_sample_rate" in supported_options:
        init_kwargs["profiles_sample_rate"] = profile_rate

    if "send_default_pii" in supported_options:
        init_kwargs["send_default_pii"] = (
            os.getenv("SENTRY_SEND_DEFAULT_PII", "false").lower() == "true"
        )

    try:
        sentry_sdk.init(**init_kwargs)
        return True
    except Exception as exc:
        logger.warning("Failed to initialize Sentry monitoring: %s", exc)
        return False


def capture_exception(exception: BaseException, **kwargs: Any) -> Optional[str]:
    """Capture an exception with Sentry if initialized."""
    return sentry_sdk.capture_exception(exception, **kwargs)


def capture_message(message: str, level: str = "info", **kwargs: Any) -> Optional[str]:
    """Capture a message with Sentry if initialized."""
    return sentry_sdk.capture_message(message, level=level, **kwargs)


def set_user(user_info: Optional[Dict[str, Any]]) -> None:
    """Attach user metadata to the active Sentry scope."""
    sentry_sdk.set_user(user_info)


def set_tag(key: str, value: Any) -> None:
    """Attach a key/value tag to the active Sentry scope."""
    sentry_sdk.set_tag(key, value)


def set_context(name: str, context: Dict[str, Any]) -> None:
    """Attach structured context to the active Sentry scope."""
    sentry_sdk.set_context(name, context)
