"""Interactive CLI test client for the A2A LangGraph server."""

from __future__ import annotations

import uuid
from typing import Any, Dict, Optional

import httpx

from ..config import get_settings
from ..utils.sentry import capture_exception, initialize_sentry, set_context
from .a2a_client import A2AClient


def print_task_result(task: Dict[str, Any]) -> None:
    """Pretty-print an A2A Task payload."""
    print(f"\nTask ID: {task['id']}")
    status = task.get("status", {})
    print(f"Status:  {status.get('state')}")

    if status.get("message") and status["message"].get("parts"):
        print(f"Agent:   {status['message']['parts'][0].get('text', '')}")

    for artifact in task.get("artifacts") or []:
        parts = artifact.get("parts") or []
        if parts:
            print(f"Output:  {parts[0].get('text', '')}")

    if task.get("artifact") and task["artifact"].get("parts"):
        print(f"Output:  {task['artifact']['parts'][0].get('text', '')}")

    print(f"Updated: {status.get('timestamp', '')}")
    print("-" * 55)


def handle_stream_event(event: Dict[str, Any]) -> None:
    """Display a single Server-Sent Event from tasks/sendSubscribe."""
    status = event.get("status")
    if status:
        state = status.get("state")
        msg_parts = (status.get("message") or {}).get("parts") or []
        msg_text = msg_parts[0].get("text", "") if msg_parts else ""
        if state == "working" and msg_text:
            print(f"  [working] {msg_text}")
        elif state in {"input-required", "failed"} and msg_text:
            print(f"  [{state}] {msg_text}")
        else:
            print(f"  [status]  {state}")

    artifact = event.get("artifact")
    if artifact and artifact.get("parts"):
        print(f"  [result]  {artifact['parts'][0].get('text', '')}")

    if event.get("final"):
        print("-" * 55)


def run_client(server_url: Optional[str] = None) -> None:
    """Run an interactive terminal session against an A2A server."""
    initialize_sentry()
    settings = get_settings()
    target_url = server_url or settings.agent_url
    client = A2AClient(target_url)

    print(f"Connecting to A2A agent at {target_url} ...")
    agent_card = client.get_agent_card()
    print(f"Agent:       {agent_card['name']} (v{agent_card['version']})")
    print(f"Description: {agent_card.get('description', '')}")
    skills = ", ".join(skill["name"] for skill in agent_card.get("skills", []))
    print(f"Skills:      {skills}")
    print("-" * 55)

    session_id = str(uuid.uuid4())
    streaming_mode = False
    print(f"Session ID: {session_id}")
    print("Commands: 'stream' to toggle SSE streaming, 'exit' to quit.")

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting session.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            break
        if user_input.lower() == "stream":
            streaming_mode = not streaming_mode
            print(f"SSE streaming mode: {'ON' if streaming_mode else 'OFF'}")
            continue

        task_id = str(uuid.uuid4())

        try:
            if streaming_mode:
                print("\nAgent (SSE stream):")
                last_event = client.stream_task(
                    task_id, session_id, user_input, handle_stream_event
                )
                while (
                    last_event
                    and (last_event.get("status") or {}).get("state") == "input-required"
                ):
                    follow_up = input("You (follow-up): ").strip()
                    if not follow_up or follow_up.lower() in {"exit", "quit"}:
                        break
                    last_event = client.stream_task(
                        task_id, session_id, follow_up, handle_stream_event
                    )
            else:
                task = client.send_task(task_id, session_id, user_input)
                print_task_result(task)

                while task.get("status", {}).get("state") == "input-required":
                    follow_up = input("You (follow-up): ").strip()
                    if not follow_up or follow_up.lower() in {"exit", "quit"}:
                        break
                    task = client.send_task(task_id, session_id, follow_up)
                    print_task_result(task)

        except Exception as exc:
            error_id = capture_exception(exc)
            set_context(
                "client_request",
                {
                    "task_id": task_id,
                    "session_id": session_id,
                    "streaming_mode": streaming_mode,
                    "user_input": user_input,
                },
            )
            print(f"Error: {exc}")
            if error_id:
                print(f"Sentry Error ID: {error_id}")


def run_demo_pipeline(server_url: Optional[str] = None) -> None:
    """Execute a full automated end-to-end A2A pipeline run against a live server."""
    settings = get_settings()
    target_url = (server_url or settings.agent_url).rstrip("/")
    client = A2AClient(target_url, timeout=180.0)

    print("=" * 68)
    print(f"A2A LIVE PIPELINE RUN -> {target_url}")
    print("=" * 68)

    # 1. Health check
    with client._sync_client() as http_client:
        health = http_client.get(f"{target_url}/health").json()
    print("\n[1/5] Server Health (/health):")
    for k, v in health.items():
        print(f"  {k}: {v}")

    # 2. Agent Card Discovery
    card = client.get_agent_card()
    print("\n[2/5] Agent Card Discovery (/.well-known/agent-card.json):")
    print(f"  Name:        {card['name']} (v{card['version']})")
    print(f"  Streaming:   {card['capabilities']['streaming']}")
    print(f"  Skills:      {', '.join(s['id'] for s in card['skills'])}")

    session_id = str(uuid.uuid4())

    # 3. Single-turn synchronous task
    print("\n[3/5] Single-Turn Task (tasks/send): 'Convert 250 USD to EUR'")
    fx_task_id = str(uuid.uuid4())
    fx_task = client.send_task(fx_task_id, session_id, "Convert 250 USD to EUR")
    print_task_result(fx_task)

    # 4. Multi-turn input-required task + tasks/get history
    print("\n[4/5] Multi-Turn Task (tasks/send -> input-required -> follow-up -> tasks/get)")
    multi_task_id = str(uuid.uuid4())
    print("  Turn 1 User: 'Convert 150 GBP'")
    turn1 = client.send_task(multi_task_id, session_id, "Convert 150 GBP")
    print_task_result(turn1)

    print("  Turn 2 User: 'into JPY'")
    turn2 = client.send_task(multi_task_id, session_id, "into JPY")
    print_task_result(turn2)

    history_task = client.get_task(multi_task_id, include_history=True)
    print(f"  tasks/get history ({len(history_task.get('history', []))} messages):")
    for idx, msg in enumerate(history_task.get("history", []), start=1):
        print(f"    {idx}. [{msg['role']}] {msg['parts'][0]['text']}")

    # 5. SSE streaming task + cancellation check
    print("\n[5/5] SSE Streaming Task (tasks/sendSubscribe): 'What is the weather in Tokyo?'")
    stream_task_id = str(uuid.uuid4())
    client.stream_task(
        stream_task_id,
        session_id,
        "What is the weather in Tokyo?",
        handle_stream_event,
    )

    canceled = client.cancel_task(fx_task_id)
    print(f"\n[Lifecycle Check] tasks/cancel({fx_task_id[:8]}...) -> state={canceled['status']['state']}")
    print("=" * 68)
    print("PIPELINE COMPLETED SUCCESSFULLY")
    print("=" * 68)


if __name__ == "__main__":
    run_client()
