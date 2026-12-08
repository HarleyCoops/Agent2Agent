"""Unified CLI entrypoint for the Agent2Agent (A2A) LangGraph server and client."""

from __future__ import annotations

import argparse
import os

from src.config import get_settings
from src.utils.sentry import initialize_sentry


def main() -> None:
    """Parse CLI arguments and launch either the A2A server or interactive client."""
    initialize_sentry()

    parser = argparse.ArgumentParser(
        description="Agent2Agent (A2A) LangGraph Server & Client"
    )
    parser.add_argument(
        "--mode",
        choices=["server", "client", "demo"],
        default="server",
        help="Run mode: 'server' (FastAPI JSON-RPC + SSE), 'client' (interactive CLI), or 'demo' (automated pipeline)",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Override SERVER_HOST (default: localhost)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Override SERVER_PORT (default: 10000)",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Target A2A server URL when running in --mode client",
    )
    args = parser.parse_args()

    if args.host:
        os.environ["SERVER_HOST"] = args.host
    if args.port:
        os.environ["SERVER_PORT"] = str(args.port)

    if args.mode == "server":
        import uvicorn

        from src.server.main import app

        settings = get_settings()
        print(f"Starting A2A server at {settings.agent_url}")
        print(f"Visual Studio: {settings.agent_url}/ui")
        print(f"Agent Card:    {settings.agent_url}/.well-known/agent-card.json")
        uvicorn.run(app, host=settings.server_host, port=settings.server_port)
    elif args.mode == "demo":
        from src.client.main import run_demo_pipeline

        run_demo_pipeline(server_url=args.url)
    else:
        from src.client.main import run_client

        run_client(server_url=args.url)


if __name__ == "__main__":
    main()
