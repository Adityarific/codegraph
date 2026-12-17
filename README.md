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

## Quick start (Docker, any machine)

Needs Docker with about 10 GB of memory for the containers (the 7B model needs about 6 GB)
and about 10 GB of disk. No GitHub token is needed just to ask questions.

```bash
git clone https://github.com/Adityarific/codegraph.git && cd codegraph
cp .env.example .env        # set NEO4J_PASSWORD (8+ characters); the rest can stay empty
docker compose up -d        # first run: pulls the models (~5 GB) and loads the graph
```

Open http://localhost:8501 (chat screen). The backend is at http://localhost:8000.
`docker compose logs -f setup` shows the first-run progress. Loading takes a few
minutes. The function summaries come from `seed/summaries/`, so no hours of summarizing.

**On a Mac with the Ollama app** (faster, it uses the GPU): run
`ollama pull qwen2.5-coder:7b && ollama pull nomic-embed-text`, then set these in `.env`
before `docker compose up -d`:

```bash
COMPOSE_PROFILES=
DOCKER_OLLAMA_URL=http://host.docker.internal:11434
```

Fixing code is off inside Docker (no write token is given to the backend). To try the
fixer, use the developer setup below.

## Developer setup

Needs Python 3.11+, Docker, and Ollama with `qwen2.5-coder:7b` and `nomic-embed-text`.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env              # then fill in real values (never commit .env)
docker compose up -d neo4j qdrant
python -m src.setup_data          # clone, graph, seed summaries, embeddings
docker build -t codegraph-sandbox:1 src/mcp_servers/sandbox   # test sandbox, once
python -m src.api.app             # backend, then in another terminal:
streamlit run ui/app.py           # chat screen
```

For the fixer, set `TARGET_REPO` (a fork you own), `GITHUB_WRITE_TOKEN` (fine-grained,
that fork only, Contents and Pull requests read and write) and `APPROVAL_SECRET`, then
check the tokens with `python -m src.check_tokens`.

## Commands

| Task | Command |
| --- | --- |
| Whole system | `docker compose up -d` |
| Unit tests | `pytest -q` |
| Service checks (need Neo4j, Qdrant, Ollama, Docker) | `pytest -m integration` |
| Lint | `ruff check .` |
| First-run setup (clone, graph, summaries, embeddings) | `python -m src.setup_data` |
| Clone the chosen repos | `python -m src.ingestion.clone` |
| Load them into Neo4j | `python -m src.ingestion.load_neo4j` |
| Summarize functions with the local model | `python -m src.ingestion.summarize` |
| Embed functions into Qdrant | `python -m src.ingestion.embed` |
| Ask the agent a question | `python -m src.agent.graph --repo psf/requests "Who calls extract_cookies_to_jar?"` |
| Propose a fix (terminal approval) | `python -m src.agent.fixer "describe the bug"` |
| Start the backend | `python -m src.api.app` |
| Open the chat screen (after the backend) | `streamlit run ui/app.py` |
| Check the GitHub tokens' rights | `python -m src.check_tokens` |
| Agent on the benchmark | `python -m eval.run_agent` |
| Baselines on the benchmark | `python -m eval.run_baselines` |
| Results table and chart | `python -m eval.report <baselines.json> <agent.json>` |
| Prompt-injection cases (live model) | `python -m eval.injection` |

Neo4j browser: http://localhost:7474 · Qdrant dashboard: http://localhost:6333/dashboard

## Results and safety

- Evaluation on 40 questions: [docs/evaluation.md](docs/evaluation.md). The agent is fully
  correct on 20/40, against 10/40 for vector search plus graph and 4/40 for plain RAG.
- Security guards, token check and prompt-injection results: [docs/security.md](docs/security.md)
- Live deployment (Oracle Cloud): [docs/deploy.md](docs/deploy.md)
- Progress report (5 pages, PDF): [docs/CodeGraph-progress-report.pdf](docs/CodeGraph-progress-report.pdf)

## Layout

- `src/ingestion/`: clone, parse, extract graph, summarize, embed
- `src/mcp_servers/`: `github/`, `codegraph/`, `sandbox/`
- `src/agent/`: LangGraph graph, state, prompts
- `src/api/`, `ui/`, `eval/`, `tests/`, `docs/`

Full plan: [docs/PLAN.md](docs/PLAN.md). Progress: [docs/PROGRESS.md](docs/PROGRESS.md).
