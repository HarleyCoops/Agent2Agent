"""State definitions for the LangGraph A2A agent."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field


TaskLifecycleState = Literal[
    "submitted",
    "created",
    "working",
    "input-required",
    "completed",
    "failed",
    "canceled",
]


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


class Message(BaseModel):
    """A single turn in the agent's internal conversation history."""

    role: Literal["user", "assistant"]
    content: str
    timestamp: str = Field(default_factory=utc_now_iso)


class AgentState(BaseModel):
    """Stateful execution context tracked across LangGraph nodes and multi-turn A2A tasks."""

    messages: List[Message] = Field(default_factory=list)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    task_state: TaskLifecycleState = "submitted"
    context: Dict[str, Any] = Field(default_factory=dict)
    last_updated: str = Field(default_factory=utc_now_iso)
    final_response: Optional[str] = None
    intermediate_responses: List[str] = Field(default_factory=list)
    error: Optional[str] = None

    @classmethod
    def coerce(cls, value: Union["AgentState", Dict[str, Any]]) -> "AgentState":
        """Convert a LangGraph state dictionary or AgentState instance into an AgentState."""
        if isinstance(value, cls):
            return value
        if isinstance(value, dict):
            return cls.model_validate(value)
        raise TypeError(f"Cannot coerce {type(value)!r} to AgentState")

    def add_user_message(self, content: str) -> None:
        """Append a user message and reset per-turn transient buffers."""
        self.messages.append(Message(role="user", content=content))
        self.intermediate_responses = []
        self.error = None
        if self.task_state == "completed":
            self.final_response = None
        self.last_updated = utc_now_iso()

    def add_assistant_message(self, content: str) -> None:
        """Append an assistant message to conversation history."""
        self.messages.append(Message(role="assistant", content=content))
        self.last_updated = utc_now_iso()

    def add_intermediate_response(self, content: str) -> None:
        """Record a progress status message for SSE streaming."""
        self.intermediate_responses.append(content)
        self.last_updated = utc_now_iso()

    def set_final_response(self, content: str) -> None:
        """Record the completed task output."""
        self.final_response = content
        self.last_updated = utc_now_iso()

    def set_error(self, error: str) -> None:
        """Transition the task into the failed state with an error message."""
        self.error = error
        self.task_state = "failed"
        self.last_updated = utc_now_iso()

    def get_conversation_history(self) -> str:
        """Render conversation history as plain text."""
        return "\n".join(f"{msg.role}: {msg.content}" for msg in self.messages)

    def get_last_user_message(self) -> Optional[str]:
        """Return the most recent user message content, if any."""
        for msg in reversed(self.messages):
            if msg.role == "user":
                return msg.content
        return None

    def get_last_assistant_message(self) -> Optional[str]:
        """Return the most recent assistant message content, if any."""
        for msg in reversed(self.messages):
            if msg.role == "assistant":
                return msg.content
        return None
