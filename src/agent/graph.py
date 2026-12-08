"""LangGraph stateful workflow implementing A2A task lifecycle transitions."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Literal, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .llm import MissingLLMConfigurationError, extract_text_content, get_chat_model
from .state import AgentState
from .tools import currency_conversion, weather_information


class ExtractedTaskIntent(BaseModel):
    """Structured intent and parameter extraction across multi-turn A2A conversations."""

    task_type: Literal["currency_conversion", "weather_information", "unknown"] = Field(
        default="unknown",
        description=(
            "The task requested by the user: 'currency_conversion', 'weather_information', "
            "or 'unknown' if unclear or unrelated."
        ),
    )
    amount: Optional[float] = Field(
        default=None,
        description="Numeric monetary amount to convert (e.g., 100.0). Omit if not specified.",
    )
    from_currency: Optional[str] = Field(
        default=None,
        description="3-letter ISO-4217 source currency code (e.g., 'USD', 'GBP'). Omit if not specified.",
    )
    to_currency: Optional[str] = Field(
        default=None,
        description="3-letter ISO-4217 target currency code (e.g., 'EUR', 'JPY'). Omit if not specified.",
    )
    location: Optional[str] = Field(
        default=None,
        description="City or geographic location for weather lookup (e.g., 'Tokyo', 'London').",
    )
    date: Optional[str] = Field(
        default=None,
        description="Optional ISO date 'YYYY-MM-DD' if the user requested a specific date.",
    )


_JSON_BLOCK_RE = re.compile(r"\{[\s\S]*\}")


def _build_lc_messages(state: AgentState) -> List[BaseMessage]:
    return [
        HumanMessage(content=msg.content)
        if msg.role == "user"
        else AIMessage(content=msg.content)
        for msg in state.messages
    ]


def _parse_intent_fallback(raw_text: str) -> ExtractedTaskIntent:
    """Parse JSON (including fenced markdown JSON) into ExtractedTaskIntent."""
    match = _JSON_BLOCK_RE.search(raw_text)
    if not match:
        return ExtractedTaskIntent(task_type="unknown")
    data = json.loads(match.group(0))
    clean = {k: v for k, v in data.items() if v is not None and v != ""}
    return ExtractedTaskIntent.model_validate(clean)


def _extract_intent_with_llm(llm: BaseChatModel, state: AgentState) -> ExtractedTaskIntent:
    """Extract structured intent and parameters using native structured output with JSON fallback."""
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "You are a parameter extraction engine for an Agent2Agent (A2A) assistant "
                    "supporting two skills:\n"
                    "1. 'currency_conversion' (requires: amount, from_currency, to_currency; optional: date)\n"
                    "2. 'weather_information' (requires: location; optional: date)\n\n"
                    "Previously collected parameters in this task session: {existing_params}\n\n"
                    "Analyze the conversation history (especially the latest user reply in context of any "
                    "question just asked by the assistant). Preserve previously collected parameters unless "
                    "the user explicitly changes them or switches to a different task. "
                    "Normalize currency names/symbols (e.g., dollars -> USD, euros -> EUR, yen -> JPY, pounds -> GBP) "
                    "to 3-letter ISO-4217 codes. Only populate fields actually provided by the user."
                ),
            ),
            MessagesPlaceholder(variable_name="messages"),
        ]
    )

    payload = {
        "existing_params": json.dumps(state.parameters),
        "messages": _build_lc_messages(state),
    }

    try:
        structured_llm = llm.with_structured_output(ExtractedTaskIntent)
        result = (prompt | structured_llm).invoke(payload)
        if isinstance(result, ExtractedTaskIntent):
            return result
        if isinstance(result, dict):
            return ExtractedTaskIntent.model_validate(result)
    except (NotImplementedError, AttributeError, ValueError, TypeError):
        pass

    # Fallback for custom/mock LLMs that return JSON text directly
    fallback_prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "Extract task parameters from the conversation and return ONLY a valid JSON object "
                    "with keys from: task_type ('currency_conversion' | 'weather_information' | 'unknown'), "
                    "amount (number), from_currency (3-letter code), to_currency (3-letter code), "
                    "location (string), date ('YYYY-MM-DD'). Omit any key not yet provided.\n"
                    "Previously collected parameters: {existing_params}"
                ),
            ),
            MessagesPlaceholder(variable_name="messages"),
        ]
    )
    raw_response = (fallback_prompt | llm).invoke(payload)
    return _parse_intent_fallback(extract_text_content(raw_response))


def _merge_intent_into_state(state: AgentState, intent: ExtractedTaskIntent) -> None:
    """Merge newly extracted parameters into state while handling task switches cleanly."""
    previous_task = state.parameters.get("task_type")
    if intent.task_type != "unknown":
        if previous_task and previous_task != intent.task_type:
            state.parameters = {}
        state.parameters["task_type"] = intent.task_type

    updates: Dict[str, Any] = {
        "amount": intent.amount,
        "from_currency": intent.from_currency.upper() if intent.from_currency else None,
        "to_currency": intent.to_currency.upper() if intent.to_currency else None,
        "location": intent.location.strip() if intent.location else None,
        "date": intent.date.strip() if intent.date else None,
    }
    for key, value in updates.items():
        if value is not None and value != "":
            state.parameters[key] = value

    # Default amount to 1.0 when user asks "What is the exchange rate from USD to EUR?"
    last_msg = (state.get_last_user_message() or "").lower()
    if (
        state.parameters.get("task_type") == "currency_conversion"
        and "amount" not in state.parameters
        and "from_currency" in state.parameters
        and "to_currency" in state.parameters
        and ("exchange rate" in last_msg or "rate between" in last_msg)
    ):
        state.parameters["amount"] = 1.0


def route_after_parse(state: AgentState) -> str:
    """Determine the next LangGraph branch after parameter extraction."""
    if state.task_state == "failed" or state.error:
        return "failed"

    task_type = state.parameters.get("task_type")
    if task_type == "currency_conversion":
        required = ("amount", "from_currency", "to_currency")
        if all(state.parameters.get(k) is not None for k in required):
            return "complete_parameters"
        return "missing_parameters"

    if task_type == "weather_information":
        if state.parameters.get("location"):
            return "complete_parameters"
        return "missing_parameters"

    return "unknown_task"


def create_agent_graph(llm: Optional[BaseChatModel] = None) -> StateGraph:
    """Construct the LangGraph StateGraph for A2A task processing.

    Args:
        llm: Optional pre-configured chat model (useful for testing or custom injection).
            When omitted, the configured Gemini or OpenAI model is resolved lazily at runtime.
    """

    def _resolve_llm() -> BaseChatModel:
        return llm if llm is not None else get_chat_model()

    def parse_input(state: AgentState) -> AgentState:
        user_message = state.get_last_user_message()
        if not user_message or not user_message.strip():
            state.set_error("No user message text found in A2A payload.")
            return state

        state.task_state = "working"
        state.add_intermediate_response("Analyzing request and extracting task parameters...")

        try:
            active_llm = _resolve_llm()
            intent = _extract_intent_with_llm(active_llm, state)
            _merge_intent_into_state(state, intent)
        except MissingLLMConfigurationError as exc:
            state.set_error(str(exc))
        except Exception as exc:
            state.set_error(f"Failed to analyze user input: {exc}")

        return state

    def handle_unknown_task(state: AgentState) -> AgentState:
        fallback_guidance = (
            "I currently expose two built-in A2A skills: **Currency Conversion** "
            "(e.g., 'Convert 100 USD to EUR') and **Weather Information** "
            "(e.g., 'What is the weather in Tokyo?').\n\n"
            "To add a new skill to me:\n"
            "1. Define a `@tool` function in `src/agent/tools.py`.\n"
            "2. Add its `task_type` and parameters to `ExtractedTaskIntent` and `execute_task` in `src/agent/graph.py`.\n"
            "3. Advertise the new `AgentSkill` in `get_agent_card()` inside `src/server/a2a_server.py` "
            "so peer A2A agents discover it automatically via `/.well-known/agent-card.json`."
        )

        try:
            active_llm = _resolve_llm()
            prompt = ChatPromptTemplate.from_messages(
                [
                    (
                        "system",
                        (
                            "You are the LangGraph Agent2Agent (A2A) Assistant running inside the "
                            "`Agent2Agent` repository.\n"
                            "Your currently active A2A skills are:\n"
                            "1. `currency_conversion` (live ECB Frankfurter exchange rates)\n"
                            "2. `weather_information` (live Open-Meteo weather forecasts)\n\n"
                            "Architecture facts for questions about extending or using you:\n"
                            "- New local tools are added as `@tool` functions in `src/agent/tools.py`.\n"
                            "- Intent extraction & routing live in `ExtractedTaskIntent`, `route_after_parse`, "
                            "and `execute_task` in `src/agent/graph.py`.\n"
                            "- Public skill discovery is advertised via `AgentSkill` entries in `get_agent_card()` "
                            "in `src/server/a2a_server.py` (`GET /.well-known/agent-card.json`).\n"
                            "- Peer A2A agents can also collaborate horizontally over JSON-RPC (`tasks/send`, "
                            "`tasks/sendSubscribe`).\n\n"
                            "Answer the user's message clearly and concisely."
                        ),
                    ),
                    MessagesPlaceholder(variable_name="messages"),
                ]
            )
            reply = (prompt | active_llm).invoke({"messages": _build_lc_messages(state)})
            answer = extract_text_content(reply) or fallback_guidance
        except Exception:
            answer = fallback_guidance

        state.add_assistant_message(answer)
        state.set_final_response(answer)
        state.task_state = "completed"
        return state

    def request_missing_parameters(state: AgentState) -> AgentState:
        task_type = state.parameters.get("task_type")

        if task_type == "currency_conversion":
            required_params = ["amount", "from_currency", "to_currency"]
            missing = [p for p in required_params if state.parameters.get(p) is None]
            collected = {k: state.parameters[k] for k in required_params if k in state.parameters}

            fallback_labels = {
                "amount": "the amount to convert",
                "from_currency": "the source currency code (e.g., USD)",
                "to_currency": "the target currency code (e.g., EUR)",
            }
            fallback_question = (
                "To complete the currency conversion, please provide "
                + ", ".join(fallback_labels[m] for m in missing)
                + "."
            )

            try:
                active_llm = _resolve_llm()
                prompt = ChatPromptTemplate.from_messages(
                    [
                        (
                            "system",
                            (
                                "You are a concise currency-conversion assistant. "
                                "Politely ask the user ONLY for the missing parameters listed below.\n"
                                "Missing parameters: {missing_params}\n"
                                "Already collected parameters: {current_params}"
                            ),
                        ),
                        MessagesPlaceholder(variable_name="messages"),
                    ]
                )
                reply = (prompt | active_llm).invoke(
                    {
                        "messages": _build_lc_messages(state),
                        "missing_params": missing,
                        "current_params": collected,
                    }
                )
                question = extract_text_content(reply) or fallback_question
            except Exception:
                question = fallback_question

            state.add_assistant_message(question)
            state.task_state = "input-required"
            return state

        if task_type == "weather_information":
            question = "Which city or location would you like weather information for?"
            state.add_assistant_message(question)
            state.task_state = "input-required"
            return state

        return handle_unknown_task(state)

    def execute_task(state: AgentState) -> AgentState:
        task_type = state.parameters.get("task_type")

        if task_type == "currency_conversion":
            try:
                amount = float(state.parameters["amount"])
                from_currency = str(state.parameters["from_currency"])
                to_currency = str(state.parameters["to_currency"])
                date = state.parameters.get("date")

                state.add_intermediate_response(
                    f"Fetching exchange rate for {amount:g} {from_currency} -> {to_currency}..."
                )
                result = currency_conversion.invoke(
                    {
                        "amount": amount,
                        "from_currency": from_currency,
                        "to_currency": to_currency,
                        "date": date,
                    }
                )
                if str(result).startswith("Error:"):
                    state.set_error(str(result))
                    return state

                state.add_assistant_message(str(result))
                state.set_final_response(str(result))
                state.task_state = "completed"
            except Exception as exc:
                state.set_error(f"Error executing currency conversion: {exc}")
            return state

        if task_type == "weather_information":
            try:
                location = str(state.parameters["location"])
                date = state.parameters.get("date")

                state.add_intermediate_response(f"Fetching weather forecast for {location}...")
                result = weather_information.invoke({"location": location, "date": date})
                if str(result).startswith("Error:"):
                    state.set_error(str(result))
                    return state

                state.add_assistant_message(str(result))
                state.set_final_response(str(result))
                state.task_state = "completed"
            except Exception as exc:
                state.set_error(f"Error executing weather lookup: {exc}")
            return state

        state.set_error(f"Unsupported task_type: {task_type}")
        return state

    graph = StateGraph(AgentState)
    graph.add_node("parse_input", parse_input)
    graph.add_node("handle_unknown_task", handle_unknown_task)
    graph.add_node("request_missing_parameters", request_missing_parameters)
    graph.add_node("execute_task", execute_task)

    graph.add_edge(START, "parse_input")
    graph.add_conditional_edges(
        "parse_input",
        route_after_parse,
        {
            "failed": END,
            "unknown_task": "handle_unknown_task",
            "missing_parameters": "request_missing_parameters",
            "complete_parameters": "execute_task",
        },
    )
    graph.add_edge("execute_task", END)
    graph.add_edge("handle_unknown_task", END)
    graph.add_edge("request_missing_parameters", END)

    return graph


def compile_agent_graph(llm: Optional[BaseChatModel] = None):
    """Compile and return an executable LangGraph CompiledStateGraph."""
    return create_agent_graph(llm=llm).compile()


# Default compiled graph (safe to import without API keys due to lazy LLM resolution)
agent_graph = compile_agent_graph()
