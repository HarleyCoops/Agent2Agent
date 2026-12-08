"""Interactive CLI test client for the A2A LangGraph server."""

from __future__ import annotations

import uuid
from typing import Any, Dict, Optional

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


if __name__ == "__main__":
    run_client()
