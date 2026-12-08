"""Pydantic v2 data models for the Agent2Agent (A2A) JSON-RPC 2.0 and HTTP+SSE protocol."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Union
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


TaskStateLiteral = Literal[
    "submitted",
    "created",
    "working",
    "input-required",
    "completed",
    "failed",
    "canceled",
    "unknown",
]


class Part(BaseModel):
    """A single content part within an A2A Message or Artifact (text, structured data, or file)."""

    model_config = ConfigDict(extra="allow")

    type: Literal["text", "data", "file"] = "text"
    text: Optional[str] = None
    data: Optional[Dict[str, Any]] = None
    file: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_part_kind(cls, raw: Any) -> Any:
        """Accept A2A v1.0 'kind' discriminator as an alias for 'type'."""
        if isinstance(raw, dict) and "type" not in raw and "kind" in raw:
            copied = dict(raw)
            copied["type"] = copied.pop("kind")
            return copied
        return raw


class Message(BaseModel):
    """A conversational message exchanged between a 'user' (client/peer agent) and 'agent'."""

    model_config = ConfigDict(extra="allow")

    role: Literal["user", "agent"]
    parts: List[Part]
    messageId: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class TaskStatus(BaseModel):
    """Current lifecycle status of an A2A Task."""

    state: TaskStateLiteral
    message: Optional[Message] = None
    timestamp: str = Field(default_factory=utc_now_iso)


class Artifact(BaseModel):
    """An output artifact emitted by an A2A agent upon or during task execution."""

    artifactId: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    parts: List[Part]
    index: int = 0
    append: Optional[bool] = None
    lastChunk: Optional[bool] = None
    metadata: Optional[Dict[str, Any]] = None


class Task(BaseModel):
    """Canonical A2A Task representation."""

    id: str
    sessionId: Optional[str] = None
    status: TaskStatus
    artifacts: Optional[List[Artifact]] = None
    history: List[Message] = Field(default_factory=list)
    metadata: Optional[Dict[str, Any]] = None


class TaskStatusUpdateEvent(BaseModel):
    """SSE event payload representing a task lifecycle transition."""

    id: str
    status: TaskStatus
    final: bool = False
    metadata: Optional[Dict[str, Any]] = None


class TaskArtifactUpdateEvent(BaseModel):
    """SSE event payload representing a newly generated or appended task artifact."""

    id: str
    artifact: Artifact
    metadata: Optional[Dict[str, Any]] = None


class TaskIdParams(BaseModel):
    """Parameters for task-ID operations such as tasks/cancel."""

    id: str
    sessionId: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class TaskQueryParams(TaskIdParams):
    """Parameters for tasks/get queries."""

    includeHistory: Optional[bool] = False
    historyLength: Optional[int] = None


class TaskSendParams(BaseModel):
    """Parameters for tasks/send, tasks/sendSubscribe, message/send, and message/stream."""

    id: str = Field(default_factory=lambda: uuid4().hex)
    sessionId: str = Field(default_factory=lambda: uuid4().hex)
    acceptedOutputModes: List[str] = Field(default_factory=lambda: ["text", "text/plain"])
    message: Message
    historyLength: Optional[int] = None
    metadata: Optional[Dict[str, Any]] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_v1_message_params(cls, raw: Any) -> Any:
        """Normalize A2A v1.0 message/send payloads (taskId / contextId) into TaskSendParams."""
        if not isinstance(raw, dict):
            return raw
        copied = dict(raw)
        msg = copied.get("message")
        if isinstance(msg, dict):
            if "id" not in copied and msg.get("taskId"):
                copied["id"] = msg["taskId"]
            if "sessionId" not in copied and msg.get("contextId"):
                copied["sessionId"] = msg["contextId"]
        if "sessionId" not in copied and copied.get("contextId"):
            copied["sessionId"] = copied["contextId"]
        if copied.get("acceptedOutputModes") is None:
            copied["acceptedOutputModes"] = ["text", "text/plain"]
        return copied


class AgentCapabilities(BaseModel):
    """Protocol capabilities supported by the agent."""

    streaming: bool = True
    pushNotifications: bool = False
    stateTransitionHistory: bool = False


class AgentSkill(BaseModel):
    """Discrete capability advertised in an Agent Card."""

    id: str
    name: str
    description: Optional[str] = None
    tags: Optional[List[str]] = None
    examples: Optional[List[str]] = None
    inputModes: Optional[List[str]] = None
    outputModes: Optional[List[str]] = None


class AgentProvider(BaseModel):
    """Organization or maintainer hosting the agent."""

    organization: str
    url: Optional[str] = None


class AgentAuthentication(BaseModel):
    """Authentication schemes accepted by the agent."""

    schemes: List[str]
    credentials: Optional[str] = None


class AgentCard(BaseModel):
    """Public discovery document published at /.well-known/agent.json and /.well-known/agent-card.json."""

    name: str
    description: Optional[str] = None
    url: str
    provider: Optional[AgentProvider] = None
    version: str
    documentationUrl: Optional[str] = None
    capabilities: AgentCapabilities
    authentication: Optional[AgentAuthentication] = None
    defaultInputModes: List[str] = Field(default_factory=lambda: ["text", "text/plain"])
    defaultOutputModes: List[str] = Field(default_factory=lambda: ["text", "text/plain"])
    skills: List[AgentSkill]


class JSONRPCError(BaseModel):
    """JSON-RPC 2.0 error object."""

    code: int
    message: str
    data: Optional[Any] = None


class JSONRPCRequest(BaseModel):
    """JSON-RPC 2.0 request envelope."""

    jsonrpc: Literal["2.0"] = "2.0"
    id: Optional[Union[int, str]] = None
    method: str
    params: Optional[Dict[str, Any]] = Field(default_factory=dict)


class JSONRPCResponse(BaseModel):
    """JSON-RPC 2.0 response envelope."""

    jsonrpc: Literal["2.0"] = "2.0"
    id: Optional[Union[int, str]] = None
    result: Optional[Any] = None
    error: Optional[JSONRPCError] = None
