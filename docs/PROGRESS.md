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
- Next task in docs/TASKS.md: one-page graph schema in `docs/schema.md`

**Blockers**
- Docker is not installed on this machine yet

## 2026-12-14: Python ast parser (Phase 2)

**Done**
- `docs/TASKS.md`: task list built from the Phase 2 and 3 checkboxes in PLAN.md
- `src/ingestion/parse_python.py`: lists each function (with `Class.method` and `outer.inner` names) and the calls inside it, with line numbers; run with `python -m src.ingestion.parse_python FILE.py`
- 14 tests in `tests/test_parse_python.py`: methods, nested functions, async, dotted calls, decorators and defaults kept outside the function, module-level calls ignored, syntax errors, file reading, script output
- Test run: `ruff check .` clean, `pytest` 20 passed (2 integration tests deselected)

**Next**
- One-page graph schema in `docs/schema.md`

**Blockers**
- Docker is still not installed, so the Neo4j task and integration tests cannot run

## 2026-12-14: Graph schema (Phase 2)

**Done**
- `docs/schema.md`: nodes File, Class, Function, Test (extra label on Function), Commit; relationships CALLS, IMPORTS, TESTS, MODIFIED_IN, plus structural CONTAINS; node ids, uniqueness constraints, known limits, and example queries for callers, impact and covering tests
- Test run: `ruff check .` clean, `pytest` 20 passed (no code changed)

**Next**
- Neo4j: one Cypher query from Python (needs Docker running)

**Blockers**
- Docker is still not installed; the next task needs it

## 2026-12-14: Docker and services running

**Done**
- Docker via Colima (installed by the Homebrew owner account); `colima start --cpu 2 --memory 4`
- `.env` created with a random Neo4j password (not committed)
- `docker compose up -d`: Neo4j healthy, Qdrant up
- Test run: `pytest -m integration` 2 passed (Neo4j `RETURN 1`, Qdrant collections)

**Next**
- Neo4j: one Cypher query from Python

**Blockers**
- None. After a reboot run `colima start` then `docker compose up -d`

## 2026-12-14: First Cypher query (Phase 2)

**Done**
- `src/mcp_servers/codegraph/queries.py`: `connect()` and `get_callers()`, the callers query from `docs/schema.md`, with parameters only (no string building) and results ordered by file and line
- 6 integration tests in `tests/test_codegraph_queries.py` against the real Neo4j: callers with file and line, no callers, unknown id, repo isolation, CONTAINS not counted as a call, injection-style id treated as text; each test cleans up its own data
- Test run: `ruff check .` clean, `pytest` 20 passed, `pytest -m integration` 8 passed

**Next**
- LangGraph toy with `interrupt()` (needs approval for the `langgraph` dependency)

**Blockers**
- Waiting on dependency approval for `langgraph`

## 2026-12-14: LangGraph approval toy (Phase 2)

**Done**
- Added dependency `langgraph` (approved), installed 1.3.3
- `src/agent/approval_demo.py`: propose -> ask_human (`interrupt()`) -> apply or reject, state saved per thread with `InMemorySaver`; only the exact value `True` approves; a `None` reply is refused and the thread stays paused (LangGraph cannot resume with `None`)
- 10 tests in `tests/test_approval_demo.py`: pauses before applying, approve applies, reject does not, non-`True` replies rejected, `None` refused, threads independent
- Test run: `ruff check .` clean, `pytest` 30 passed, `pytest -m integration` 8 passed

**Next**
- FastMCP toy: one server with a `read_file` tool, called from a LangGraph agent (needs approval for `fastmcp` and `langchain`)

**Blockers**
- Waiting on dependency approval for `fastmcp` and `langchain`
