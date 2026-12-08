"""ASGI application entrypoint for the FastAPI A2A server."""

from __future__ import annotations

import uvicorn

from ..config import get_settings
from ..utils.sentry import initialize_sentry
from .a2a_server import A2AServer

initialize_sentry()

server = A2AServer()
app = server.app


def run_server() -> None:
    """Start the Uvicorn HTTP server using configured host and port."""
    settings = get_settings()
    print(f"Starting A2A server at {settings.agent_url}")
    print(f"Agent Card URL: {settings.agent_url}/.well-known/agent-card.json")
    uvicorn.run(app, host=settings.server_host, port=settings.server_port)


if __name__ == "__main__":
    run_server()
