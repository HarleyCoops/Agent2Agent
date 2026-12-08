# Agent2Agent (A2A) — LangGraph Server, Client & Multi-Framework Reference

![A2A Banner](A2A/images/A2A_banner.png)

A modernized engineering showcase and reference implementation of the **Agent2Agent (A2A) Protocol** — an open JSON-RPC 2.0 and HTTP + Server-Sent Events (SSE) standard enabling **opaque AI agents built on heterogeneous frameworks to discover capabilities, negotiate modalities, delegate stateful multi-turn tasks, and exchange structured artifacts**.

While the **Model Context Protocol (MCP)** standardizes *vertical* agent-to-tool and agent-to-data access, **A2A** standardizes *horizontal* agent-to-agent collaboration without requiring agents to expose internal memory, prompts, or proprietary graphs.

---

## Core Aim of This Repository

1. **Zero-API-Key LangGraph + FastAPI A2A Service (`src/`)**: A standalone, end-to-end A2A server and `httpx` client powered directly by **Gemini CLI (`gemini`) and OpenAI Codex CLI (`codex`) subscription logins** — requiring **no API keys and no vendor Python API SDKs**. Wraps a stateful **LangGraph** workflow behind standard A2A discovery (`/.well-known/agent-card.json`), synchronous JSON-RPC task execution (`tasks/send` / `message/send`), real-time SSE streaming (`tasks/sendSubscribe` / `message/stream`), multi-turn clarification (`input-required`), task inspection (`tasks/get`), and cancellation (`tasks/cancel`).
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

    subgraph CLI["CLI Subscription LLM Layer (No API Keys)"]
        GeminiCLI["GeminiCLIChatModel<br/>(gemini -m gemini-4-hydrogen)"]
        CodexCLI["CodexCLIChatModel<br/>(codex exec)"]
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
    Parse <--> GeminiCLI
    GeminiCLI -. "auto fallback" .-> CodexCLI
    Parse --> Check
    Check -- "missing_parameters" --> Ask
    Ask <--> GeminiCLI
    Check -- "unknown_task" --> Unknown
    Check -- "complete_parameters" --> Exec
    Exec --> FX
    Exec --> WX
```

### Key Engineering Highlights (v2.1)

- **100% CLI Subscription Authentication (No API Keys or Vendor API SDKs)**: Uses custom LangChain `BaseChatModel` adapters ([src/agent/llm.py](src/agent/llm.py)) over headless **`gemini` CLI** (Google subscription OAuth) and **`codex` CLI** (`codex login` ChatGPT Plus/Pro/Team subscription OAuth). Subprocesses explicitly strip `GEMINI_API_KEY`, `GOOGLE_API_KEY`, and `OPENAI_API_KEY` so calls never trigger pay-per-token API billing.
- **Gemini 4 Default Models**: Defaults to **`gemini-4-hydrogen`** for fast tool-using agents (configurable to `gemini-4-neon`, `gemini-4-carbon`, or `gemini-4-argon`), with automatic failover to `codex exec` in `LLM_PROVIDER=auto` mode.
- **LangChain 1.x & LangGraph 1.x Native**: Built on `langgraph>=1.2.25`, `langchain-core>=1.9.2`, `fastapi>=0.165.2`, and `pydantic>=2.14.4`.
- **Structured Multi-Turn Parameter Extraction**: Uses Pydantic v2 structured outputs (`llm.with_structured_output(ExtractedTaskIntent)`) with conversation history and prior parameter merging so follow-up turns (e.g., `"Convert 100 USD"` $\rightarrow$ `input-required` $\rightarrow$ `"to JPY"`) complete seamlessly.
- **A2A v0.3 & v1.0 Wire Compatibility**: Supports `GET /.well-known/agent-card.json` and `GET /.well-known/agent.json`, `tasks/send` and `message/send`, `tasks/sendSubscribe` and `message/stream`, optional `sessionId` / `contextId` normalization, and `Part` `type` / `kind` aliases.
- **Live Keyless Tools with Deterministic Offline Fallback**: Queries live ECB exchange rates (`api.frankfurter.app`) and Open-Meteo weather forecasts (`api.open-meteo.com`), automatically falling back to deterministic local data when offline or during tests (`ENABLE_LIVE_TOOLS=false`).

---

## Repository Structure

```text
Agent2Agent/
├── src/
│   ├── config.py                  # CLI executable discovery (`gemini` / `codex`) & app settings
│   ├── agent/
│   │   ├── llm.py                 # GeminiCLIChatModel, CodexCLIChatModel & FallbackCLIChatModel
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
│   └── test_a2a_e2e.py            # CLI adapter unit tests + ASGI end-to-end JSON-RPC & SSE tests
├── A2A/                           # Multi-framework A2A reference suite & JSON Schema spec
├── A2A_Documentation.md           # High-level A2A protocol conceptual overview
├── A2A_Technical_Specifications.md# JSON-RPC 2.0 methods, schemas & error code reference
├── A2A_LangGraph_Guide.md         # Step-by-step tutorial on building LangGraph A2A agents
├── A2A_LangGraph_Implementation.md# Deep dive into multi-turn state mapping & streaming
├── main.py                        # Unified CLI entrypoint (`--mode server` | `--mode client`)
├── pyproject.toml                 # PEP 621 package metadata, `a2a-demo` CLI & pytest config
├── requirements.txt               # Direct runtime dependencies (zero vendor API SDKs)
└── .env.example                   # Environment variable template
```

---

## CLI Subscription Authentication & Model Configuration

Instead of API keys, sign in once using either (or both) official subscription CLIs:

```bash
# 1. Google Gemini CLI (Google AI Pro / Ultra / Code Assist subscription)
npm install -g @google/gemini-cli
gemini            # Complete browser OAuth login once

# 2. OpenAI Codex CLI (ChatGPT Plus / Pro / Team subscription)
npm install -g @openai/codex
codex login       # Complete browser ChatGPT OAuth login once
```

| Provider | `LLM_PROVIDER` | CLI Binary | Default Model | Additional Options |
| :--- | :--- | :--- | :--- | :--- |
| **Auto (Default)** | `auto` | `gemini` $\rightarrow$ `codex` | `gemini-4-hydrogen` | Tries Gemini 4 CLI first; fails over to Codex CLI automatically |
| **Google Gemini 4 CLI** | `gemini` | `gemini` | `gemini-4-hydrogen` | `gemini-4-neon`, `gemini-4-carbon`, `gemini-4-argon` (`GEMINI_MODEL`) |
| **OpenAI Codex CLI** | `openai` | `codex` | ChatGPT subscription default | Optional `-m` override via `OPENAI_MODEL` |

> **Workspace Note:** If your Google account is a Google Workspace Gemini Code Assist license rather than a personal Google AI subscription, set `GOOGLE_CLOUD_PROJECT=<your-project-id>` in `.env`.

### Environment Variables (`.env`)

```bash
cp .env.example .env
```

```ini
# "auto" (Gemini 4 primary + Codex fallback), "gemini", or "openai"
LLM_PROVIDER=auto

# Gemini 4 model selection
GEMINI_MODEL=gemini-4-hydrogen
GOOGLE_CLOUD_PROJECT=

# Optional OpenAI Codex model override (leave blank to use ChatGPT subscription default)
OPENAI_MODEL=

# Server Binding
SERVER_HOST=localhost
SERVER_PORT=10000

# Live HTTP Tools ("false" forces offline reference rates / deterministic weather)
ENABLE_LIVE_TOOLS=true
```

---

## Quickstart

### 1. Install Python Dependencies

Requires **Python 3.11+** (tested on Python 3.12):

```bash
uv venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
uv pip install -r requirements.txt
uv pip install -e . --no-deps
```

### 2. Start the A2A Server

```bash
python main.py --mode server
# Or via the installed console script:
a2a-demo --mode server --host localhost --port 10000
```

Endpoints exposed:
- `GET  http://localhost:10000/ui` — **Interactive Browser Visual Pipeline Studio** (live chat + 5-stage pipeline visualizer + real-time JSON-RPC/SSE wire inspector)
- `GET  http://localhost:10000/.well-known/agent-card.json` — Standard A2A v1.0 Agent Card discovery
- `GET  http://localhost:10000/.well-known/agent.json` — A2A v0.3 Agent Card discovery
- `GET  http://localhost:10000/health` — Readiness & detected CLI subscription availability
- `POST http://localhost:10000/` — A2A JSON-RPC 2.0 & SSE endpoint

### 3. Run the Interactive A2A Client

In a second terminal:

```bash
python main.py --mode client
```

- Single-turn queries: `Convert 250 USD to EUR` or `What is the weather in Tokyo?`
- Multi-turn `input-required` flow: type `Convert 100 USD`, then reply `to JPY` at the follow-up prompt.
- Type `stream` to toggle real-time **Server-Sent Events (`tasks/sendSubscribe`)** streaming mode.

---

## Protocol Wire Examples

### Check CLI Subscription Health

```bash
curl -s http://localhost:10000/health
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

---

## Multi-Framework Reference Samples (`A2A/`)

[`A2A/samples/python`](A2A/samples/python) contains upstream cross-framework A2A reference agents configured with **Gemini 4** defaults (`gemini-4-hydrogen` for worker agents, `gemini-4-neon` for the multi-agent host orchestrator, and `gemini-3.1-flash-image` for native image output).

---

## Running Tests

```bash
# Run CLI adapter unit tests & end-to-end A2A JSON-RPC + SSE tests
pytest -v

# Run reference task manager & cache tests
PYTHONPATH=A2A/samples/python pytest A2A/tests/test_in_memory_cache.py A2A/tests/common/test_task_manager.py -v
```

---

## License

Licensed under the **Apache License 2.0** — see [A2A/LICENSE](A2A/LICENSE) for details.
