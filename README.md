# Agent2Agent (A2A) — LangGraph Server, Client & Multi-Framework Reference

![A2A Banner](A2A/images/A2A_banner.png)

A modernized engineering showcase and reference implementation of the **Agent2Agent (A2A) Protocol** — an open JSON-RPC 2.0 and HTTP + Server-Sent Events (SSE) standard enabling **opaque AI agents built on heterogeneous frameworks to discover capabilities, negotiate modalities, delegate stateful multi-turn tasks, and exchange structured artifacts**.

While the **Model Context Protocol (MCP)** standardizes *vertical* agent-to-tool and agent-to-data access, **A2A** standardizes *horizontal* agent-to-agent collaboration without requiring agents to expose internal memory, prompts, or proprietary graphs.

---

## Core Aim of This Repository

This repository serves two interconnected goals:

1. **Production-Pattern LangGraph + FastAPI A2A Service (`src/`)**: A standalone, end-to-end A2A server and `httpx` client demonstrating how to wrap a stateful **LangGraph** workflow behind standard A2A discovery (`/.well-known/agent-card.json`), synchronous JSON-RPC task execution (`tasks/send` / `message/send`), real-time SSE streaming (`tasks/sendSubscribe` / `message/stream`), multi-turn clarification (`input-required`), task inspection (`tasks/get`), and cancellation (`tasks/cancel`).
2. **Multi-Framework A2A Interoperability Reference (`A2A/` & Companion Guides)**: A complete workspace of cross-framework A2A reference agents (**LangGraph**, **Google ADK**, **CrewAI**, and **Genkit/TypeScript**), a multi-agent host orchestrator, JSON Schema protocol specifications, and deep-dive implementation guides.

---

## Architecture

```mermaid
flowchart LR
    subgraph Client["Peer Agent / A2AClient (httpx + httpx-sse)"]
        Discover["GET /.well-known/agent-card.json"]
        RPC["POST / (JSON-RPC 2.0)"]
        SSE["POST / (SSE Stream)"]
    end

    subgraph Server["FastAPI A2AServer (src/server)"]
        Router["JSON-RPC & Discovery Router"]
        Sessions["Session & Task Store"]
    end

    subgraph Graph["LangGraph StateGraph (src/agent)"]
        Parse["parse_input<br/>(Structured Output)"]
        Check{"route_after_parse"}
        Ask["request_missing_parameters<br/>(state: input-required)"]
        Unknown["handle_unknown_task<br/>(state: input-required)"]
        Exec["execute_task<br/>(state: completed)"]
    end

    subgraph Tools["Live Tools + Offline Fallback"]
        FX["CurrencyConverter<br/>(ECB Frankfurter API)"]
        WX["WeatherService<br/>(Open-Meteo API)"]
    end

    Discover --> Router
    RPC --> Router
    SSE --> Router
    Router <--> Sessions
    Router --> Parse
    Parse --> Check
    Check -- "missing_parameters" --> Ask
    Check -- "unknown_task" --> Unknown
    Check -- "complete_parameters" --> Exec
    Exec --> FX
    Exec --> WX
```

### Key Engineering Highlights (v2.0)

- **LangChain 1.x & LangGraph 1.x Native**: Built on `langgraph>=1.2.25`, `langchain-core>=1.9.2`, `langchain-google-genai>=4.5.4`, `langchain-openai>=1.8.8`, and `pydantic>=2.14.4`.
- **Structured Multi-Turn Parameter Extraction**: Uses Pydantic v2 structured outputs (`llm.with_structured_output(ExtractedTaskIntent)`) with full conversation history and prior task parameter merging so follow-up turns (e.g., `"Convert 100 USD"` $\rightarrow$ `input-required` $\rightarrow$ `"to JPY"`) complete seamlessly.
- **Lazy, Provider-Agnostic LLM Resolution**: Zero import-time crashes when API keys are absent; automatically detects **Google Gemini** or **OpenAI** credentials and filters out template placeholders.
- **A2A v0.3 & v1.0 Wire Compatibility**: Supports `GET /.well-known/agent-card.json` and `GET /.well-known/agent.json`, `tasks/send` and `message/send`, `tasks/sendSubscribe` and `message/stream`, optional `sessionId` / `contextId` normalization, and `Part` `type` / `kind` aliases.
- **Live Keyless Tools with Deterministic Offline Fallback**: Queries live ECB exchange rates (`api.frankfurter.app`) and Open-Meteo weather forecasts (`api.open-meteo.com`), automatically falling back to deterministic local data when offline or during tests (`ENABLE_LIVE_TOOLS=false`).
- **Sentry v3 Observability**: Optional tracing and exception capture compatible with `sentry-sdk>=3.0`.

---

## Repository Structure

```text
Agent2Agent/
├── src/
│   ├── config.py                  # Environment loader, placeholder sanitizer & settings
│   ├── agent/
│   │   ├── llm.py                 # Lazy Gemini / OpenAI chat model factory & block normalizer
│   │   ├── state.py               # Pydantic v2 AgentState & lifecycle state helpers
│   │   ├── tools.py               # CurrencyConverter (Frankfurter) & WeatherService (Open-Meteo)
│   │   └── graph.py               # LangGraph StateGraph workflow & structured intent router
│   ├── server/
│   │   ├── a2a_models.py          # A2A JSON-RPC 2.0, Task, Artifact, SSE & AgentCard models
│   │   ├── a2a_server.py          # FastAPI JSON-RPC + SSE server implementation
│   │   └── main.py                # Uvicorn ASGI entrypoint
│   ├── client/
│   │   ├── a2a_client.py          # Sync & async A2AClient built on httpx + httpx-sse
│   │   └── main.py                # Interactive terminal client with multi-turn & SSE support
│   └── utils/
│       └── sentry.py              # Optional Sentry v2/v3 error & trace monitoring
├── tests/
│   └── test_a2a_e2e.py            # End-to-end discovery, multi-turn, SSE & error test suite
├── A2A/                           # Multi-framework A2A reference suite & JSON Schema spec
│   ├── specification/json/a2a.json
│   ├── samples/python/            # LangGraph, Google ADK, CrewAI agents & Multi-Agent Host
│   ├── samples/js/                # TypeScript / Genkit A2A samples
│   ├── demo/ui/                   # Interactive multi-agent web UI
│   └── tests/                     # Reference task manager, cache & schema tests
├── A2A_Documentation.md           # High-level A2A protocol conceptual overview
├── A2A_Technical_Specifications.md# JSON-RPC 2.0 methods, schemas & error code reference
├── A2A_LangGraph_Guide.md         # Step-by-step tutorial on building LangGraph A2A agents
├── A2A_LangGraph_Implementation.md# Deep dive into multi-turn state mapping & streaming
├── main.py                        # Unified CLI entrypoint (`--mode server` | `--mode client`)
├── pyproject.toml                 # PEP 621 package metadata, `a2a-demo` CLI & pytest config
├── requirements.txt               # Direct runtime dependencies
└── .env.example                   # Environment variable template
```

---

## Model Configuration

The agent supports both **Google Gemini** and **OpenAI** models out of the box. Provider selection is automatic based on which API key is present, or can be pinned explicitly via `LLM_PROVIDER`.

| Provider | Env Key(s) | Default Model | Other Gemini 4 / Upgrade Options |
| :--- | :--- | :--- | :--- |
| **Google Gemini 4 (Agents)** | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `gemini-4-hydrogen` | `gemini-4-neon`, `gemini-4-carbon`, `gemini-4-argon` |
| **Google Gemini 4 (Multi-Agent Host)** | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `gemini-4-neon` | Configurable via `GEMINI_ORCHESTRATOR_MODEL` / `GEMINI_MODEL` |
| **Google Gemini (Image Sample)** | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `gemini-3.1-flash-image` | Configurable via `GEMINI_IMAGE_MODEL` |
| **OpenAI (Optional Fallback)** | `OPENAI_API_KEY` | `gpt-6.2-sol` | `gpt-6.2-astra`, `gpt-6-luna` |

### Environment Variables (`.env`)

Copy `.env.example` to `.env` and set at least one provider API key:

```bash
cp .env.example .env
```

```ini
# Optional: "google" or "openai" (auto-detected if left blank)
LLM_PROVIDER=

# Google Gemini 4 (Primary Default)
GEMINI_API_KEY=your_actual_key
GEMINI_MODEL=gemini-4-hydrogen

# OpenAI
OPENAI_API_KEY=
OPENAI_MODEL=gpt-6.2-sol

# Server Binding
SERVER_HOST=localhost
SERVER_PORT=10000

# Live HTTP Tools ("false" forces offline reference rates / deterministic weather)
ENABLE_LIVE_TOOLS=true
```

---

## Quickstart

### 1. Install Dependencies

Requires **Python 3.11+** (tested on Python 3.12). Using [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`:

```bash
# Using uv
uv venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
uv pip install -r requirements.txt
uv pip install -e . --no-deps

# Or using standard pip
pip install -r requirements.txt
pip install -e . --no-deps
```

### 2. Start the A2A Server

```bash
python main.py --mode server
# Or via the installed console script:
a2a-demo --mode server --host localhost --port 10000
```

Once running, the server exposes:
- `GET  http://localhost:10000/.well-known/agent-card.json` — Standard A2A v1.0 Agent Card discovery
- `GET  http://localhost:10000/.well-known/agent.json` — A2A v0.3 Agent Card discovery
- `GET  http://localhost:10000/health` — Readiness & active LLM provider check
- `POST http://localhost:10000/` — A2A JSON-RPC 2.0 & SSE endpoint

### 3. Run the Interactive A2A Client

In a second terminal:

```bash
python main.py --mode client
```

Inside the interactive prompt:
- Ask complete queries: `Convert 250 USD to EUR` or `What is the weather in Tokyo?`
- Test multi-turn `input-required` elicitation: type `Convert 100 USD` and answer the agent's follow-up prompt (`to JPY`).
- Type `stream` to toggle real-time **Server-Sent Events (`tasks/sendSubscribe`)** streaming mode.
- Type `exit` to quit.

---

## Protocol Wire Examples

### Discover the Agent Card

```bash
curl -s http://localhost:10000/.well-known/agent-card.json
```

### Send a Synchronous Task (`tasks/send`)

```bash
curl -s -X POST http://localhost:10000/ \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "id": "req-1",
    "method": "tasks/send",
    "params": {
      "id": "task-101",
      "sessionId": "session-1",
      "message": {
        "role": "user",
        "parts": [{"type": "text", "text": "Convert 100 USD to EUR"}]
      }
    }
  }'
```

### Stream Task Updates via SSE (`tasks/sendSubscribe`)

```bash
curl -N -X POST http://localhost:10000/ \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "id": "req-2",
    "method": "tasks/sendSubscribe",
    "params": {
      "id": "task-102",
      "sessionId": "session-1",
      "message": {
        "role": "user",
        "parts": [{"type": "text", "text": "What is the weather in London?"}]
      }
    }
  }'
```

### Programmatic Async Python Client (`src.client.A2AClient`)

```python
import asyncio
from src.client import A2AClient

async def main() -> None:
    client = A2AClient("http://localhost:10000")

    card = await client.aget_agent_card()
    print("Connected to:", card["name"], [s["id"] for s in card["skills"]])

    async for event in client.astream_task(
        task_id="demo-task-1",
        session_id="demo-session-1",
        message="Convert 500 GBP to JPY",
    ):
        print("SSE event:", event)

asyncio.run(main())
```

---

## Multi-Framework Reference Samples (`A2A/`)

In addition to the root FastAPI + LangGraph implementation, [`A2A/samples/python`](A2A/samples/python) provides multi-framework A2A reference agents updated to use **Gemini 4** (`gemini-4-hydrogen` for worker agents, `gemini-4-neon` for the multi-agent host orchestrator, and `gemini-3.1-flash-image` for native image output):

| Sample | Path | Framework | Highlights |
| :--- | :--- | :--- | :--- |
| **Currency Agent** | `A2A/samples/python/agents/langgraph` | LangGraph ReAct + `MemorySaver` | Streaming + JWKS push notifications |
| **Reimbursement Agent** | `A2A/samples/python/agents/google_adk` | Google ADK (`google-adk`) | Dynamic JSON Schema form generation & processing |
| **Image Generation Agent** | `A2A/samples/python/agents/crewai` | CrewAI + `google-genai` | Multimodal image generation & iterative editing |
| **Multi-Agent Host** | `A2A/samples/python/hosts/multiagent` | Google ADK Host | Dynamic Agent Card discovery & cross-agent task routing |

To run any Python reference agent with `uv`:

```bash
cd A2A/samples/python
uv run agents/langgraph
```

---

## Running Tests

The test suite runs hermetically offline (`ENABLE_LIVE_TOOLS=false`) using deterministic mock LLM responses and `httpx.ASGITransport` against the real FastAPI ASGI app:

```bash
# Run root unit & end-to-end A2A JSON-RPC + SSE tests
pytest -v

# Run reference task manager & cache tests
PYTHONPATH=A2A/samples/python pytest A2A/tests/test_in_memory_cache.py A2A/tests/common/test_task_manager.py -v
```

---

## License

Licensed under the **Apache License 2.0** — see [A2A/LICENSE](A2A/LICENSE) for details.
