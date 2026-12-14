# Progress log

## 2026-12-14: Repository skeleton (Phase 2)

**Done**
- Own git repository in `Project_01`; project name fixed as CodeGraph
- Folders for ingestion, MCP servers (github, codegraph, sandbox), agent, API, UI, eval, tests
- `pyproject.toml` (Python 3.11+, pytest and Ruff settings), `.env.example`, `.gitignore` (ignores `.env`)
- `docker-compose.yml` for Neo4j 5.26 and Qdrant v1.20.3, bound to localhost only
- `src/config.py`: reads settings from the environment, hides secrets in `repr`, with unit tests
- Integration tests that check Neo4j and Qdrant answer (skip when services are down)

**Next**
- Install Docker, run `docker compose up -d`, then `pytest -m integration`
- Phase 2 toy demos: LangGraph `interrupt()` pause, FastMCP `read_file` tool, one Cypher query
- One-page graph schema in `docs/schema.md`

**Blockers**
- Docker is not installed on this machine yet
