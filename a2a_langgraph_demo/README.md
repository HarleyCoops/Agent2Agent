# A2A LangGraph Demo (Consolidated to Repository Root)

The standalone **LangGraph + FastAPI Agent2Agent (A2A)** implementation has been consolidated into the repository root (`../src/` and `../main.py`) to eliminate duplicate code trees.

## Quick Run

From the repository root (`Agent2Agent/`):

```bash
pip install -r requirements.txt
python main.py --mode server
```

In a second terminal:

```bash
python main.py --mode client
```

> **Compatibility Note:** Running `python main.py` from inside `a2a_langgraph_demo/` continues to work and automatically forwards to the root entrypoint (and loads `.env` from either the repository root or `a2a_langgraph_demo/.env`).

See the main [README.md](../README.md) for full architecture, protocol endpoints, and model configuration details.
