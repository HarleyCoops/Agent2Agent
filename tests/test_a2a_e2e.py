"""Unit and end-to-end integration tests for the A2A LangGraph agent, server, and client."""

from __future__ import annotations

import json
import re
from typing import Any, List, Optional

import httpx
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from src.agent import (
    AgentState,
    CurrencyConverter,
    ExtractedTaskIntent,
    MissingLLMConfigurationError,
    WeatherService,
    compile_agent_graph,
    extract_text_content,
    get_chat_model,
)
from src.client import A2AClient, A2AClientError
from src.config import clean_api_key, get_settings
from src.server import A2AServer
from src.utils.sentry import initialize_sentry


class DeterministicMockChatModel(BaseChatModel):
    """Deterministic local chat model for testing LangGraph structured extraction and prompts."""

    @property
    def _llm_type(self) -> str:
        return "deterministic-mock"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        system_text = str(messages[0].content) if messages else ""
        last_user = ""
        for msg in reversed(messages):
            if msg.type == "human":
                last_user = str(msg.content)
                break

        if "Politely ask the user ONLY for the missing parameters" in system_text:
            reply = "Which target currency would you like to convert into (for example, EUR or JPY)?"
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])

        intent = self._parse_rule_based(last_user)
        return ChatResult(
            generations=[
                ChatGeneration(message=AIMessage(content=intent.model_dump_json(exclude_none=True)))
            ]
        )

    @staticmethod
    def _parse_rule_based(text: str) -> ExtractedTaskIntent:
        lower = text.lower().strip()

        # Full conversion pattern: "Convert 100 USD to EUR"
        full_fx = re.search(
            r"(\d+(?:\.\d+)?)\s*([a-z]{3})\s+(?:to|in|into)\s+([a-z]{3})", lower
        )
        if full_fx:
            return ExtractedTaskIntent(
                task_type="currency_conversion",
                amount=float(full_fx.group(1)),
                from_currency=full_fx.group(2).upper(),
                to_currency=full_fx.group(3).upper(),
            )

        # Partial conversion pattern: "Convert 100 USD"
        partial_fx = re.search(r"convert\s+(\d+(?:\.\d+)?)\s*([a-z]{3})\b", lower)
        if partial_fx:
            return ExtractedTaskIntent(
                task_type="currency_conversion",
                amount=float(partial_fx.group(1)),
                from_currency=partial_fx.group(2).upper(),
            )

        # Follow-up currency reply: "JPY" or "to JPY"
        followup_fx = re.fullmatch(r"(?:to\s+)?([a-z]{3})", lower)
        if followup_fx:
            return ExtractedTaskIntent(
                task_type="currency_conversion",
                to_currency=followup_fx.group(1).upper(),
            )

        # Weather pattern: "weather in Tokyo"
        wx = re.search(r"weather(?:\s+like)?\s+(?:in|for)\s+([a-z\s]+?)(?:\?|$)", lower)
        if wx:
            return ExtractedTaskIntent(
                task_type="weather_information",
                location=wx.group(1).strip().title(),
            )

        if "weather" in lower:
            return ExtractedTaskIntent(task_type="weather_information")

        return ExtractedTaskIntent(task_type="unknown")


@pytest.fixture(autouse=True)
def force_offline_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests run deterministically offline without hitting external APIs."""
    monkeypatch.setenv("ENABLE_LIVE_TOOLS", "false")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")


@pytest.fixture
def mock_graph():
    return compile_agent_graph(llm=DeterministicMockChatModel())


@pytest.fixture
def a2a_server(mock_graph) -> A2AServer:
    return A2AServer(graph=mock_graph)


@pytest.fixture
def async_a2a_client(a2a_server: A2AServer) -> A2AClient:
    transport = httpx.ASGITransport(app=a2a_server.app)
    return A2AClient(url="http://testserver", async_transport=transport)


# -----------------------------------------------------------------------------
# Configuration & LLM helper unit tests
# -----------------------------------------------------------------------------


def test_clean_api_key_rejects_placeholders() -> None:
    assert clean_api_key(None) is None
    assert clean_api_key("   ") is None
    assert clean_api_key("your_openai_api_key_here") is None
    assert clean_api_key("your_gemini_api_key_here") is None
    assert clean_api_key("AIzaSyRealKey123") == "AIzaSyRealKey123"


def test_provider_autodetection_and_missing_key_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "your_openai_api_key_here")
    monkeypatch.setenv("LLM_PROVIDER", "")

    settings = get_settings()
    assert settings.llm_provider is None
    assert settings.gemini_model == "gemini-4-hydrogen"
    assert settings.openai_model == "gpt-6.2-sol"

    with pytest.raises(MissingLLMConfigurationError):
        get_chat_model()


def test_extract_text_content_handles_multimodal_and_thinking_blocks() -> None:
    msg = AIMessage(
        content=[
            {"type": "thinking", "thinking": "Internal reasoning step..."},
            {"type": "text", "text": "Hello from Gemini 4!"},
        ]
    )
    assert extract_text_content(msg) == "Hello from Gemini 4!"


def test_initialize_sentry_v3_options(monkeypatch: pytest.MonkeyPatch, mocker: Any) -> None:
    mock_init = mocker.patch("src.utils.sentry.sentry_sdk.init")
    monkeypatch.setenv("SENTRY_DSN", "https://public@example.ingest.sentry.io/123456")
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "0.25")
    monkeypatch.setenv("SENTRY_PROFILES_SAMPLE_RATE", "0.0")

    assert initialize_sentry() is True
    mock_init.assert_called_once()
    called_kwargs = mock_init.call_args.kwargs
    assert "send_default_pii" not in called_kwargs
    assert called_kwargs["profile_session_sample_rate"] == 0.0
    assert called_kwargs["traces_sample_rate"] == 0.25


# -----------------------------------------------------------------------------
# Domain tools unit tests
# -----------------------------------------------------------------------------


def test_currency_converter_offline_and_identity() -> None:
    converter = CurrencyConverter()

    same = converter.convert(50, "usd", "USD", use_live=False)
    assert same["success"] is True
    assert same["result"] == 50.0
    assert same["rate"] == 1.0

    fx = converter.convert(100, "USD", "EUR", use_live=False)
    assert fx["success"] is True
    assert fx["result"] == pytest.approx(92.0)
    assert fx["source"] == "offline-reference"

    bad = converter.convert(100, "USD", "XYZ", use_live=False)
    assert bad["success"] is False
    assert "XYZ" in bad["error"]


def test_weather_service_deterministic_offline() -> None:
    service = WeatherService()
    first = service.get_weather("Tokyo", date="2026-12-08", use_live=False)
    second = service.get_weather("Tokyo", date="2026-12-08", use_live=False)

    assert first["success"] is True
    assert first["source"] == "offline-simulated"
    assert first["temperature"] == second["temperature"]
    assert first["condition"] == second["condition"]


# -----------------------------------------------------------------------------
# End-to-end A2A Server + Client tests (Discovery, Sync, Multi-turn, SSE, Errors)
# -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agent_card_discovery_endpoints(
    a2a_server: A2AServer, async_a2a_client: A2AClient
) -> None:
    card = await async_a2a_client.aget_agent_card()
    assert card["name"] == "LangGraph A2A Agent"
    assert card["capabilities"]["streaming"] is True
    skill_ids = {s["id"] for s in card["skills"]}
    assert {"currency_conversion", "weather_information"} <= skill_ids

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=a2a_server.app), base_url="http://testserver"
    ) as raw_http:
        legacy_wk = await raw_http.get("/.well-known/agent.json")
        assert legacy_wk.status_code == 200
        assert legacy_wk.json()["name"] == card["name"]

        health = await raw_http.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_single_turn_currency_and_weather_tasks(async_a2a_client: A2AClient) -> None:
    fx_task = await async_a2a_client.asend_task(
        task_id="task-fx-1",
        session_id="sess-1",
        message="Convert 100 USD to EUR",
    )
    assert fx_task["status"]["state"] == "completed"
    artifact_text = fx_task["artifacts"][0]["parts"][0]["text"]
    assert "100 USD = 92.00 EUR" in artifact_text

    wx_task = await async_a2a_client.asend_task(
        task_id="task-wx-1",
        session_id="sess-1",
        message="What is the weather in Tokyo?",
    )
    assert wx_task["status"]["state"] == "completed"
    wx_text = wx_task["artifacts"][0]["parts"][0]["text"]
    assert "Weather for Tokyo" in wx_text


@pytest.mark.asyncio
async def test_multi_turn_input_required_lifecycle_and_history(
    async_a2a_client: A2AClient,
) -> None:
    # Turn 1: missing target currency -> input-required
    turn1 = await async_a2a_client.asend_task(
        task_id="task-multi-1",
        session_id="sess-multi",
        message="Convert 100 USD",
    )
    assert turn1["status"]["state"] == "input-required"
    assert "currency" in turn1["status"]["message"]["parts"][0]["text"].lower()

    # Turn 2: supply missing target currency on the SAME task_id -> completed
    turn2 = await async_a2a_client.asend_task(
        task_id="task-multi-1",
        session_id="sess-multi",
        message="to JPY",
    )
    assert turn2["status"]["state"] == "completed"
    assert "100 USD = 15340.00 JPY" in turn2["artifacts"][0]["parts"][0]["text"]

    # Query task by id WITHOUT sessionId (official A2A tasks/get pattern) + includeHistory
    fetched = await async_a2a_client.aget_task("task-multi-1", include_history=True)
    assert fetched["status"]["state"] == "completed"
    assert len(fetched["history"]) == 4  # user, agent question, user follow-up, agent answer


@pytest.mark.asyncio
async def test_sse_streaming_lifecycle(async_a2a_client: A2AClient) -> None:
    events = []
    async for event in async_a2a_client.astream_task(
        task_id="task-stream-1",
        session_id="sess-stream",
        message="Convert 50 USD to GBP",
    ):
        events.append(event)

    assert len(events) >= 3
    # First event: working status
    assert events[0]["status"]["state"] == "working"
    assert events[0]["final"] is False

    # Artifact update event present
    artifact_events = [e for e in events if "artifact" in e]
    assert len(artifact_events) == 1
    assert "50 USD = 39.00 GBP" in artifact_events[0]["artifact"]["parts"][0]["text"]

    # Final event: completed with final=True
    assert events[-1]["status"]["state"] == "completed"
    assert events[-1]["final"] is True


@pytest.mark.asyncio
async def test_a2a_v1_message_send_and_task_cancellation(
    a2a_server: A2AServer, async_a2a_client: A2AClient
) -> None:
    # Test A2A v1.0 message/send alias with 'kind': 'text' and 'contextId'
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=a2a_server.app), base_url="http://testserver"
    ) as raw_http:
        v1_resp = await raw_http.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": "rpc-v1",
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "taskId": "task-v1-1",
                        "contextId": "ctx-v1",
                        "parts": [{"kind": "text", "text": "What is the weather in London?"}],
                    }
                },
            },
        )
        assert v1_resp.status_code == 200
        v1_body = v1_resp.json()
        assert v1_body["result"]["id"] == "task-v1-1"
        assert v1_body["result"]["status"]["state"] == "completed"

    # Cancel task and verify canceled state
    canceled = await async_a2a_client.acancel_task("task-v1-1")
    assert canceled["status"]["state"] == "canceled"


@pytest.mark.asyncio
async def test_jsonrpc_error_handling(
    a2a_server: A2AServer, async_a2a_client: A2AClient
) -> None:
    with pytest.raises(A2AClientError) as exc_info:
        await async_a2a_client.aget_task("nonexistent-task-id")
    assert exc_info.value.code == -32001

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=a2a_server.app), base_url="http://testserver"
    ) as raw_http:
        bad_json = await raw_http.post("/", content=b"{invalid json")
        assert bad_json.status_code == 400
        assert bad_json.json()["error"]["code"] == -32700

        unknown_method = await raw_http.post(
            "/",
            json={"jsonrpc": "2.0", "id": 99, "method": "unknown/method", "params": {}},
        )
        assert unknown_method.status_code == 404
        assert unknown_method.json()["error"]["code"] == -32601
