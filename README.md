# CodeGraph

CodeGraph is an AI agent that answers questions about a Python GitHub repository using a
knowledge graph of its code (GraphRAG), and drafts fixes that a human must approve first.
Final-year BTech major project.

## Problem

Developers lose a lot of time finding and understanding code before they can fix anything,
and today's AI tools either cannot see the real project or are unsafe to let change it.
Chatbots only see pasted code, search finds similar text instead of connected code, and
letting an AI edit code on its own risks broken builds and leaked secrets.

CodeGraph records every file, function, class, test and commit as a graph, lets an agent
answer with file-and-line citations, and only changes code on a new branch after a human
approves the diff.

## Setup

Needs Python 3.11+, Docker, and Ollama with `qwen2.5-coder:7b` and `nomic-embed-text` pulled.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # then fill in real values
docker compose up -d        # Neo4j and Qdrant
```

## Commands

| Task | Command |
| --- | --- |
| Start services | `docker compose up -d` |
| Unit tests | `pytest -q` |
| Service checks | `pytest -m integration` |
| Lint | `ruff check .` |
| Clone the chosen repos | `python -m src.ingestion.clone` |
| Load them into Neo4j | `python -m src.ingestion.load_neo4j` |
| Summarize functions (local Ollama) | `python -m src.ingestion.summarize` |
| Embed functions into Qdrant | `python -m src.ingestion.embed` |
| Start the CodeGraph MCP server (stdio) | `python -m src.mcp_servers.codegraph.server` |
| Ask the agent a question | `python -m src.agent.graph --repo psf/requests "Who calls extract_cookies_to_jar?"` |
| Run the agent on the benchmark | `python -m eval.run_agent` |
| Start the backend | `python -m src.api.app` |
| Open the chat screen (after the backend) | `streamlit run ui/app.py` |
| Make the spot-check sheet | `python -m eval.spot_check` |
| Benchmark | `python -m eval.run` (later) |

Neo4j browser: http://localhost:7474 · Qdrant dashboard: http://localhost:6333/dashboard

## Layout

- `src/ingestion/`: clone, parse, extract graph, summarize, embed
- `src/mcp_servers/`: `github/`, `codegraph/`, `sandbox/`
- `src/agent/`: LangGraph graph, state, prompts
- `src/api/`, `ui/`, `eval/`, `tests/`, `docs/`

Full plan: [docs/PLAN.md](docs/PLAN.md). Progress: [docs/PROGRESS.md](docs/PROGRESS.md).
