"""Modern Agent2Agent (A2A) HTTP + JSON-RPC 2.0 + SSE client built on httpx."""

from __future__ import annotations

import json
from urllib.parse import urlparse
import uuid
from typing import Any, AsyncIterator, Callable, Dict, Iterator, Optional

import httpx
from httpx_sse import aconnect_sse, connect_sse


class A2AClientError(RuntimeError):
    """Raised when an A2A server returns an HTTP failure or JSON-RPC error payload."""

    def __init__(
        self,
        message: str,
        code: Optional[int] = None,
        data: Optional[Any] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


class A2AClient:
    """Synchronous and asynchronous client for interacting with A2A-compliant agents."""

    def __init__(
        self,
        url: str = "http://localhost:10000",
        timeout: float = 60.0,
        transport: Optional[httpx.BaseTransport] = None,
        async_transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.url = url.rstrip("/")
        self.rpc_url = f"{self.url}/"
        self.timeout = timeout
        self._transport = transport
        self._async_transport = async_transport
        parsed_host = (urlparse(self.url).hostname or "").lower()
        self._trust_env = parsed_host not in {"localhost", "127.0.0.1", "::1"}

    def _sync_client(self) -> httpx.Client:
        transport = (
            self._transport
            if self._transport is not None
            else httpx.HTTPTransport(retries=2)
        )
        return httpx.Client(
            timeout=self.timeout,
            transport=transport,
            trust_env=self._trust_env,
        )

    def _async_client(self) -> httpx.AsyncClient:
        transport = (
            self._async_transport
            if self._async_transport is not None
            else httpx.AsyncHTTPTransport(retries=2)
        )
        return httpx.AsyncClient(
            timeout=self.timeout,
            transport=transport,
            trust_env=self._trust_env,
        )

    @staticmethod
    def _build_rpc_envelope(method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": method,
            "params": params,
        }

    @staticmethod
    def _unwrap_rpc_response(response: httpx.Response) -> Any:
        try:
            body = response.json()
        except ValueError as exc:
            raise A2AClientError(
                f"Non-JSON response (HTTP {response.status_code}): {response.text}"
            ) from exc

        if isinstance(body, dict) and body.get("error"):
            err = body["error"]
            raise A2AClientError(
                err.get("message", "A2A JSON-RPC error"),
                code=err.get("code"),
                data=err.get("data"),
            )

        if response.status_code >= 400:
            raise A2AClientError(f"HTTP {response.status_code}: {response.text}")

        return body.get("result")

    @staticmethod
    def _build_task_send_params(
        task_id: str,
        session_id: str,
        message: str,
        history_length: Optional[int] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "id": task_id,
            "sessionId": session_id,
            "acceptedOutputModes": ["text", "text/plain"],
            "message": {
                "role": "user",
                "parts": [{"type": "text", "text": message}],
            },
        }
        if history_length is not None:
            params["historyLength"] = history_length
        return params

    # -------------------------------------------------------------------------
    # Synchronous API
    # -------------------------------------------------------------------------

    def get_agent_card(self) -> Dict[str, Any]:
        """Discover the remote agent's AgentCard via well-known endpoints with JSON-RPC fallback."""
        with self._sync_client() as client:
            for path in ("/.well-known/agent-card.json", "/.well-known/agent.json"):
                resp = client.get(f"{self.url}{path}")
                if resp.status_code == 200:
                    return resp.json()

            rpc_resp = client.post(
                self.rpc_url,
                json=self._build_rpc_envelope("agent/getCard", {}),
            )
            return self._unwrap_rpc_response(rpc_resp)

    def send_task(
        self,
        task_id: str,
        session_id: str,
        message: str,
        history_length: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Send a synchronous tasks/send request and return the resulting Task object."""
        envelope = self._build_rpc_envelope(
            "tasks/send",
            self._build_task_send_params(task_id, session_id, message, history_length),
        )
        with self._sync_client() as client:
            resp = client.post(self.rpc_url, json=envelope)
            return self._unwrap_rpc_response(resp)

    def iter_stream_task(
        self,
        task_id: str,
        session_id: str,
        message: str,
    ) -> Iterator[Dict[str, Any]]:
        """Yield SSE update events from tasks/sendSubscribe."""
        envelope = self._build_rpc_envelope(
            "tasks/sendSubscribe",
            self._build_task_send_params(task_id, session_id, message),
        )
        with self._sync_client() as client:
            with connect_sse(client, "POST", self.rpc_url, json=envelope) as event_source:
                if event_source.response.status_code >= 400:
                    event_source.response.read()
                    self._unwrap_rpc_response(event_source.response)
                for sse in event_source.iter_sse():
                    if not sse.data:
                        continue
                    payload = json.loads(sse.data)
                    if payload.get("error"):
                        err = payload["error"]
                        raise A2AClientError(
                            err.get("message", "SSE error"),
                            code=err.get("code"),
                            data=err.get("data"),
                        )
                    yield payload["result"]

    def stream_task(
        self,
        task_id: str,
        session_id: str,
        message: str,
        callback: Callable[[Dict[str, Any]], None],
    ) -> Optional[Dict[str, Any]]:
        """Stream a task and invoke callback for each SSE event, returning the final event."""
        last_event: Optional[Dict[str, Any]] = None
        for event in self.iter_stream_task(task_id, session_id, message):
            last_event = event
            callback(event)
        return last_event

    def get_task(
        self,
        task_id: str,
        session_id: Optional[str] = None,
        include_history: bool = False,
        history_length: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Fetch current task status, artifacts, and optional conversation history."""
        params: Dict[str, Any] = {"id": task_id, "includeHistory": include_history}
        if session_id is not None:
            params["sessionId"] = session_id
        if history_length is not None:
            params["historyLength"] = history_length

        with self._sync_client() as client:
            resp = client.post(self.rpc_url, json=self._build_rpc_envelope("tasks/get", params))
            return self._unwrap_rpc_response(resp)

    def cancel_task(self, task_id: str, session_id: Optional[str] = None) -> Dict[str, Any]:
        """Cancel an active or input-required task."""
        params: Dict[str, Any] = {"id": task_id}
        if session_id is not None:
            params["sessionId"] = session_id

        with self._sync_client() as client:
            resp = client.post(self.rpc_url, json=self._build_rpc_envelope("tasks/cancel", params))
            return self._unwrap_rpc_response(resp)

    # -------------------------------------------------------------------------
    # Asynchronous API
    # -------------------------------------------------------------------------

    async def aget_agent_card(self) -> Dict[str, Any]:
        """Asynchronously fetch the remote agent's AgentCard."""
        async with self._async_client() as client:
            for path in ("/.well-known/agent-card.json", "/.well-known/agent.json"):
                resp = await client.get(f"{self.url}{path}")
                if resp.status_code == 200:
                    return resp.json()

            rpc_resp = await client.post(
                self.rpc_url,
                json=self._build_rpc_envelope("agent/getCard", {}),
            )
            return self._unwrap_rpc_response(rpc_resp)

    async def asend_task(
        self,
        task_id: str,
        session_id: str,
        message: str,
        history_length: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Asynchronously send a tasks/send request."""
        envelope = self._build_rpc_envelope(
            "tasks/send",
            self._build_task_send_params(task_id, session_id, message, history_length),
        )
        async with self._async_client() as client:
            resp = await client.post(self.rpc_url, json=envelope)
            return self._unwrap_rpc_response(resp)

    async def astream_task(
        self,
        task_id: str,
        session_id: str,
        message: str,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Asynchronously iterate over SSE events from tasks/sendSubscribe."""
        envelope = self._build_rpc_envelope(
            "tasks/sendSubscribe",
            self._build_task_send_params(task_id, session_id, message),
        )
        async with self._async_client() as client:
            async with aconnect_sse(client, "POST", self.rpc_url, json=envelope) as event_source:
                if event_source.response.status_code >= 400:
                    await event_source.response.aread()
                    self._unwrap_rpc_response(event_source.response)
                async for sse in event_source.aiter_sse():
                    if not sse.data:
                        continue
                    payload = json.loads(sse.data)
                    if payload.get("error"):
                        err = payload["error"]
                        raise A2AClientError(
                            err.get("message", "SSE error"),
                            code=err.get("code"),
                            data=err.get("data"),
                        )
                    yield payload["result"]

    async def aget_task(
        self,
        task_id: str,
        session_id: Optional[str] = None,
        include_history: bool = False,
        history_length: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Asynchronously query task status and artifacts."""
        params: Dict[str, Any] = {"id": task_id, "includeHistory": include_history}
        if session_id is not None:
            params["sessionId"] = session_id
        if history_length is not None:
            params["historyLength"] = history_length

        async with self._async_client() as client:
            resp = await client.post(
                self.rpc_url,
                json=self._build_rpc_envelope("tasks/get", params),
            )
            return self._unwrap_rpc_response(resp)

    async def acancel_task(
        self,
        task_id: str,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Asynchronously cancel a task."""
        params: Dict[str, Any] = {"id": task_id}
        if session_id is not None:
            params["sessionId"] = session_id

        async with self._async_client() as client:
            resp = await client.post(
                self.rpc_url,
                json=self._build_rpc_envelope("tasks/cancel", params),
            )
            return self._unwrap_rpc_response(resp)
