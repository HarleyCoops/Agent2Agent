"""FastAPI implementation of an Agent2Agent (A2A) JSON-RPC 2.0 and SSE server."""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError
from sse_starlette.sse import EventSourceResponse

from ..agent import AgentState, agent_graph
from ..config import get_settings
from ..utils.sentry import capture_exception, set_context
from .a2a_models import (
    AgentCapabilities,
    AgentCard,
    AgentProvider,
    AgentSkill,
    Artifact,
    JSONRPCError,
    JSONRPCRequest,
    JSONRPCResponse,
    Message,
    Part,
    Task,
    TaskArtifactUpdateEvent,
    TaskIdParams,
    TaskQueryParams,
    TaskSendParams,
    TaskStatus,
    TaskStatusUpdateEvent,
    utc_now_iso,
)
from .ui import VISUAL_STUDIO_HTML

logger = logging.getLogger(__name__)

# Standard JSON-RPC 2.0 & A2A error codes
ERR_PARSE_ERROR = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL_ERROR = -32603
ERR_TASK_NOT_FOUND = -32001
ERR_SESSION_NOT_FOUND = -32002


class A2AProtocolError(Exception):
    """Structured A2A JSON-RPC protocol error."""

    def __init__(self, code: int, message: str, data: Optional[Any] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class A2AServer:
    """Agent2Agent protocol server backed by FastAPI and LangGraph."""

    def __init__(self, graph: Any = None) -> None:
        self.graph = graph if graph is not None else agent_graph
        self.sessions: Dict[str, Dict[str, AgentState]] = {}
        self.task_index: Dict[str, str] = {}

        self.app = FastAPI(
            title="A2A LangGraph Server",
            version=get_settings().agent_version,
            description="Agent2Agent (A2A) JSON-RPC 2.0 + SSE server powered by LangGraph",
        )
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        # Well-known A2A discovery endpoints (v0.3 & v1.0) + visual studio UI + health + JSON-RPC endpoint
        self.app.get("/.well-known/agent.json")(self.handle_well_known_card)
        self.app.get("/.well-known/agent-card.json")(self.handle_well_known_card)
        self.app.get("/health")(self.handle_health)
        self.app.get("/ui")(self.handle_visual_ui)
        self.app.post("/")(self.handle_jsonrpc)

    async def handle_visual_ui(self) -> HTMLResponse:
        """Serve the interactive browser Visual Pipeline Studio."""
        return HTMLResponse(content=VISUAL_STUDIO_HTML)

    async def handle_well_known_card(self) -> JSONResponse:
        """Serve the Agent Card via standard HTTP GET discovery."""
        return JSONResponse(content=self.get_agent_card().model_dump(exclude_none=True))

    async def handle_health(self) -> JSONResponse:
        """Return runtime readiness and active CLI subscription provider info."""
        settings = get_settings()
        return JSONResponse(
            content={
                "status": "ok",
                "agent": settings.agent_name,
                "version": settings.agent_version,
                "auth_mode": "cli-subscription",
                "llm_provider": settings.llm_provider,
                "gemini_cli_available": bool(settings.gemini_cli_path),
                "codex_cli_available": bool(settings.codex_cli_path),
                "gemini_model": settings.gemini_model,
                "openai_model": settings.openai_model or "cli-subscription-default",
            }
        )

    async def handle_jsonrpc(self, request: Request):
        """Dispatch incoming A2A JSON-RPC 2.0 requests."""
        request_id: Any = None
        method_name = "unknown"

        try:
            raw_body = await request.body()
            try:
                data = json.loads(raw_body)
            except json.JSONDecodeError as exc:
                return self._error_response(
                    None,
                    ERR_PARSE_ERROR,
                    "Invalid JSON payload",
                    {"detail": str(exc)},
                    status_code=400,
                )

            try:
                rpc_req = JSONRPCRequest.model_validate(data)
            except ValidationError as exc:
                request_id = data.get("id") if isinstance(data, dict) else None
                return self._error_response(
                    request_id,
                    ERR_INVALID_REQUEST,
                    "Invalid JSON-RPC 2.0 request",
                    {"errors": exc.errors()},
                    status_code=400,
                )

            request_id = rpc_req.id
            method_name = rpc_req.method
            params_dict = rpc_req.params or {}

            if method_name == "agent/getCard":
                return self._result_response(request_id, self.get_agent_card())

            if method_name in {"tasks/send", "message/send"}:
                params = self._validate_params(TaskSendParams, params_dict)
                task = await self.process_task(params)
                return self._result_response(request_id, task)

            if method_name in {"tasks/sendSubscribe", "message/stream"}:
                params = self._validate_params(TaskSendParams, params_dict)
                return EventSourceResponse(self.stream_task(params, request_id))

            if method_name == "tasks/get":
                params = self._validate_params(TaskQueryParams, params_dict)
                task = self.get_task(params)
                return self._result_response(request_id, task)

            if method_name == "tasks/cancel":
                params = self._validate_params(TaskIdParams, params_dict)
                task = self.cancel_task(params)
                return self._result_response(request_id, task)

            return self._error_response(
                request_id,
                ERR_METHOD_NOT_FOUND,
                f"Method '{method_name}' not found",
                {"method": method_name},
                status_code=404,
            )

        except A2AProtocolError as exc:
            return self._error_response(request_id, exc.code, exc.message, exc.data)

        except Exception as exc:
            error_id = capture_exception(exc)
            set_context("jsonrpc_request", {"method": method_name, "id": request_id})
            logger.exception("Unhandled exception while processing JSON-RPC method '%s'", method_name)
            return self._error_response(
                request_id,
                ERR_INTERNAL_ERROR,
                "Internal server error",
                {"error": str(exc), "error_id": error_id},
                status_code=500,
            )

    @staticmethod
    def _validate_params(model_cls: Any, params_dict: Dict[str, Any]) -> Any:
        try:
            return model_cls.model_validate(params_dict)
        except ValidationError as exc:
            raise A2AProtocolError(
                ERR_INVALID_PARAMS,
                f"Invalid parameters for {model_cls.__name__}",
                {"errors": json.loads(exc.json())},
            ) from exc

    @staticmethod
    def _result_response(request_id: Any, result: Any) -> JSONResponse:
        envelope = JSONRPCResponse(id=request_id, result=result)
        return JSONResponse(content=envelope.model_dump(exclude_none=True))

    @staticmethod
    def _error_response(
        request_id: Any,
        code: int,
        message: str,
        data: Optional[Any] = None,
        status_code: int = 200,
    ) -> JSONResponse:
        envelope = JSONRPCResponse(
            id=request_id,
            error=JSONRPCError(code=code, message=message, data=data),
        )
        return JSONResponse(
            content=envelope.model_dump(exclude_none=True),
            status_code=status_code,
        )

    def get_agent_card(self) -> AgentCard:
        """Build the public A2A AgentCard from current configuration."""
        settings = get_settings()
        return AgentCard(
            name=settings.agent_name,
            description=settings.agent_description,
            url=settings.agent_url,
            provider=AgentProvider(
                organization="Agent2Agent LangGraph Reference",
                url="https://github.com/HarleyCoops/Agent2Agent",
            ),
            version=settings.agent_version,
            documentationUrl="https://github.com/HarleyCoops/Agent2Agent#readme",
            capabilities=AgentCapabilities(
                streaming=True,
                pushNotifications=False,
                stateTransitionHistory=False,
            ),
            defaultInputModes=["text", "text/plain"],
            defaultOutputModes=["text", "text/plain"],
            skills=[
                AgentSkill(
                    id="currency_conversion",
                    name="Currency Conversion",
                    description="Convert monetary amounts across ISO-4217 currencies using live ECB rates with offline fallback.",
                    tags=["finance", "currency", "fx"],
                    examples=[
                        "Convert 100 USD to EUR",
                        "How much is 50 GBP in JPY?",
                    ],
                    inputModes=["text", "text/plain"],
                    outputModes=["text", "text/plain"],
                ),
                AgentSkill(
                    id="weather_information",
                    name="Weather Information",
                    description="Retrieve current weather conditions, temperature, humidity, and wind speed for global cities.",
                    tags=["weather", "forecast", "meteorology"],
                    examples=[
                        "What's the weather like in London?",
                        "Weather report for Tokyo",
                    ],
                    inputModes=["text", "text/plain"],
                    outputModes=["text", "text/plain"],
                ),
            ],
        )

    def get_or_create_task_state(self, session_id: str, task_id: str) -> AgentState:
        """Retrieve existing task state or initialize a new one inside the session."""
        session = self.sessions.setdefault(session_id, {})
        if task_id not in session:
            session[task_id] = AgentState()
        self.task_index[task_id] = session_id
        return session[task_id]

    def _lookup_task_state(
        self, task_id: str, session_id: Optional[str] = None
    ) -> Tuple[str, AgentState]:
        """Locate a stored task by (session_id, task_id) or by task_id alone."""
        if session_id is not None:
            if session_id not in self.sessions:
                raise A2AProtocolError(
                    ERR_SESSION_NOT_FOUND,
                    f"Session '{session_id}' not found",
                    {"sessionId": session_id},
                )
            if task_id not in self.sessions[session_id]:
                raise A2AProtocolError(
                    ERR_TASK_NOT_FOUND,
                    f"Task '{task_id}' not found in session '{session_id}'",
                    {"id": task_id, "sessionId": session_id},
                )
            return session_id, self.sessions[session_id][task_id]

        indexed_session = self.task_index.get(task_id)
        if indexed_session and task_id in self.sessions.get(indexed_session, {}):
            return indexed_session, self.sessions[indexed_session][task_id]

        raise A2AProtocolError(
            ERR_TASK_NOT_FOUND,
            f"Task '{task_id}' not found",
            {"id": task_id},
        )

    @staticmethod
    def _extract_user_text(message: Message) -> str:
        texts = [
            part.text.strip()
            for part in message.parts
            if part.type == "text" and part.text and part.text.strip()
        ]
        return "\n".join(texts)

    @staticmethod
    def _build_history(
        state: AgentState,
        include_history: bool = False,
        history_length: Optional[int] = None,
    ) -> List[Message]:
        if not include_history and not history_length:
            return []
        source_messages = state.messages
        if history_length is not None and history_length >= 0:
            source_messages = source_messages[-history_length:] if history_length > 0 else []
        return [
            Message(
                role="user" if m.role == "user" else "agent",
                parts=[Part(type="text", text=m.content)],
            )
            for m in source_messages
        ]

    def _state_to_task(
        self,
        task_id: str,
        session_id: str,
        state: AgentState,
        include_history: bool = False,
        history_length: Optional[int] = None,
    ) -> Task:
        status_message: Optional[Message] = None
        artifacts: Optional[List[Artifact]] = None

        if state.task_state == "completed" and state.final_response:
            artifacts = [
                Artifact(
                    name="response",
                    parts=[Part(type="text", text=state.final_response)],
                    index=0,
                    lastChunk=True,
                )
            ]
        elif state.task_state == "input-required":
            assistant_msg = state.get_last_assistant_message()
            if assistant_msg:
                status_message = Message(
                    role="agent",
                    parts=[Part(type="text", text=assistant_msg)],
                )
        elif state.task_state == "failed" and state.error:
            status_message = Message(
                role="agent",
                parts=[Part(type="text", text=state.error)],
            )

        return Task(
            id=task_id,
            sessionId=session_id,
            status=TaskStatus(
                state=state.task_state,
                message=status_message,
                timestamp=state.last_updated or utc_now_iso(),
            ),
            artifacts=artifacts,
            history=self._build_history(
                state, include_history=include_history, history_length=history_length
            ),
        )

    async def process_task(self, params: TaskSendParams) -> Task:
        """Execute a synchronous A2A task transition through the LangGraph workflow."""
        state = self.get_or_create_task_state(params.sessionId, params.id)
        if state.task_state == "canceled":
            return self._state_to_task(
                params.id,
                params.sessionId,
                state,
                history_length=params.historyLength,
            )

        user_text = self._extract_user_text(params.message)
        state.add_user_message(user_text)

        raw_result = await self.graph.ainvoke(state)
        updated_state = AgentState.coerce(raw_result)
        self.sessions[params.sessionId][params.id] = updated_state

        return self._state_to_task(
            params.id,
            params.sessionId,
            updated_state,
            history_length=params.historyLength,
        )

    async def stream_task(
        self, params: TaskSendParams, request_id: Any
    ) -> AsyncGenerator[Dict[str, str], None]:
        """Execute an A2A task with real-time Server-Sent Events (SSE) updates."""
        state = self.get_or_create_task_state(params.sessionId, params.id)
        if state.task_state == "canceled":
            yield self._sse_payload(
                request_id,
                TaskStatusUpdateEvent(
                    id=params.id,
                    status=TaskStatus(state="canceled", timestamp=state.last_updated),
                    final=True,
                ),
            )
            return

        user_text = self._extract_user_text(params.message)
        state.add_user_message(user_text)

        # 1. Emit initial working state event
        yield self._sse_payload(
            request_id,
            TaskStatusUpdateEvent(
                id=params.id,
                status=TaskStatus(
                    state="working",
                    message=Message(
                        role="agent",
                        parts=[Part(type="text", text="Processing your request...")],
                    ),
                ),
                final=False,
            ),
        )

        emitted_count = 0
        latest_state = state

        try:
            async for snapshot in self.graph.astream(state, stream_mode="values"):
                latest_state = AgentState.coerce(snapshot)
                self.sessions[params.sessionId][params.id] = latest_state

                new_messages = latest_state.intermediate_responses[emitted_count:]
                for progress_text in new_messages:
                    emitted_count += 1
                    yield self._sse_payload(
                        request_id,
                        TaskStatusUpdateEvent(
                            id=params.id,
                            status=TaskStatus(
                                state="working",
                                message=Message(
                                    role="agent",
                                    parts=[Part(type="text", text=progress_text)],
                                ),
                            ),
                            final=False,
                        ),
                    )
        except Exception as exc:
            latest_state.set_error(f"Streaming execution error: {exc}")
            self.sessions[params.sessionId][params.id] = latest_state

        # 2. Emit artifact event if task completed with output
        if latest_state.task_state == "completed" and latest_state.final_response:
            yield self._sse_payload(
                request_id,
                TaskArtifactUpdateEvent(
                    id=params.id,
                    artifact=Artifact(
                        name="response",
                        parts=[Part(type="text", text=latest_state.final_response)],
                        index=0,
                        append=False,
                        lastChunk=True,
                    ),
                ),
            )

        # 3. Emit terminal status event (completed, input-required, or failed)
        final_message: Optional[Message] = None
        if latest_state.task_state == "input-required":
            prompt_text = latest_state.get_last_assistant_message()
            if prompt_text:
                final_message = Message(
                    role="agent",
                    parts=[Part(type="text", text=prompt_text)],
                )
        elif latest_state.task_state == "failed" and latest_state.error:
            final_message = Message(
                role="agent",
                parts=[Part(type="text", text=latest_state.error)],
            )

        yield self._sse_payload(
            request_id,
            TaskStatusUpdateEvent(
                id=params.id,
                status=TaskStatus(
                    state=latest_state.task_state,
                    message=final_message,
                    timestamp=latest_state.last_updated or utc_now_iso(),
                ),
                final=True,
            ),
        )

    def get_task(self, params: TaskQueryParams) -> Task:
        """Retrieve current status, artifacts, and optional history for a task."""
        resolved_session, state = self._lookup_task_state(params.id, params.sessionId)
        return self._state_to_task(
            params.id,
            resolved_session,
            state,
            include_history=bool(params.includeHistory),
            history_length=params.historyLength,
        )

    def cancel_task(self, params: TaskIdParams) -> Task:
        """Transition a task to the canceled terminal state."""
        resolved_session, state = self._lookup_task_state(params.id, params.sessionId)
        state.task_state = "canceled"
        state.last_updated = utc_now_iso()
        return self._state_to_task(params.id, resolved_session, state)

    @staticmethod
    def _sse_payload(request_id: Any, event_model: Any) -> Dict[str, str]:
        """Serialize a JSON-RPC response dict for sse-starlette EventSourceResponse."""
        envelope = JSONRPCResponse(id=request_id, result=event_model)
        return {"data": json.dumps(envelope.model_dump(exclude_none=True))}
