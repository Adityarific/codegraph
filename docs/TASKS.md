# Tasks

Every task needed for the working system, end to end, from [PLAN.md](PLAN.md) Phases 2 to 7.
Literature review and report work are out of scope (decided 2026-12-14).
Work top to bottom: the next unchecked task is the one to do. Tick a task only after
its tests pass. Tasks marked *(needs dependency)* wait for approval of a new package.

## Phase 2: Learn the core tools and build a skeleton

- [x] Create the repository skeleton (ingestion, MCP servers, agent, API, UI, eval, tests)
- [x] Write a `docker-compose` file that starts Neo4j and Qdrant
- [x] Python `ast`: write a script that lists functions and the calls inside each one
- [x] Write the graph schema on one page (`docs/schema.md`): nodes File, Function, Class, Test, Commit; relationships CALLS, IMPORTS, TESTS, MODIFIED_IN
- [x] Neo4j: one Cypher query from Python (needs Docker running)
- [x] LangGraph: toy graph that pauses with `interrupt()` and resumes *(needs dependency: langgraph)*
- [x] FastMCP: one server with a `read_file` tool, called from a LangGraph agent *(needs dependency: fastmcp, langchain)*

## Phase 3: Code graph and retrieval

- [x] Choose 2 or 3 small open-source Python repositories that have tests and CI (`eval/repos.toml`: python-dotenv, itsdangerous, requests, pinned commits)
- [x] Parse each repository: functions, classes, calls, imports and tests
- [x] Load the result into Neo4j and spot-check about 20 functions by hand (`docs/spotcheck.md`: 0 wrong edges, 13/20 fully correct, 7/20 only known-limit misses)
- [x] Add commit history so each file links to the commits that changed it (renames followed; 66/72 files match `git log --follow` exactly, rest explained)
- [x] Summarize each function with the local model (`gemma4:e2b` via Ollama), cached by file hash (991/991; rerun asks the model 0 times)
- [x] Embed code chunks and summaries into Qdrant (`nomic-embed-text`, 768 dimensions) (991 points, one per function, 37 s)
- [x] Build three retrievers: keyword, vector, hybrid (vector then graph expansion) (`src/mcp_servers/codegraph/retrieve.py`; test code left out by default)
- [x] Expose `find_symbol`, `get_callers`, `impact_analysis`, `semantic_search` as the CodeGraph MCP server (`src/mcp_servers/codegraph/server.py`, checked over stdio on requests)
- [x] Write the first 10 benchmark questions with hand-checked answers (`eval/questions/benchmark.toml`; 2 marked hard)

## Phase 4: Read-only agent

- [x] GitHub MCP server, read tools: workflow runs, CI logs, commits, pull requests (`src/mcp_servers/github/`)
- [x] LangGraph agent on `gemma4:e2b`: router, investigator, retriever, step limit, file-and-line citations in every answer (`src/agent/graph.py`)
- [x] Tracing so every step and tool call can be replayed (LangSmith, project `codegraph`; every trace masked by `src/tracing.py`)
- [x] FastAPI backend for the agent (`src/api/app.py`: /health, /repos, /ask)
- [x] Streamlit chat screen: answer, sources, tool steps (`ui/app.py`)
- [x] Run the 10 benchmark questions and write down every failure and its cause (`eval/results/agent-2026-12-14.md`: 13, 15 and 14 of 27 must-cite items over three runs, 0 wrong citations)

## Phase 5: Approval flow and sandbox

- [x] Fixer step that proposes a change as a diff with a written reason (`src/agent/fixer.py`)
- [x] Pause with `interrupt()` and show an approval card (diff, reason, tests to run) in the UI (Fix mode in `ui/app.py`, `/fix` endpoints)
- [x] GitHub write tools (create branch, edit file, open draft PR) that refuse to run without a valid approval record (`src/approval.py`, `src/mcp_servers/github/write_server.py`)
- [x] Tests that call each write tool without approval and confirm it is refused
- [x] Sandbox MCP server: Docker container, no network, time/memory/CPU limits, one fixed test command (`src/mcp_servers/sandbox/`)
- [x] Retry loop with a maximum number of attempts; every retry goes back through approval (MAX_ATTEMPTS = 3)
- [x] Audit log: who approved what, which tool ran, what it returned (`src/audit.py`, `data/audit.jsonl`; the approve step is logged when the approval card is built)
- [x] One full run: question, proposed diff, approval, passing tests, draft pull request (2026-12-16: python-dotenv issue 776, https://github.com/Adityarific/python-dotenv/pull/1)

## Phase 6: Evaluation

- [x] Grow the benchmark to 30-50 questions with hand-checked answers (40)
- [x] Run the four setups (keyword, vector, vector plus graph, full agent) on the same questions
- [x] Record correctness, citation accuracy, tool calls, time per answer
- [x] Results table and charts; explain at least five failures (docs/evaluation.md)

## Phase 7: Security and deployment

- [x] Mask secrets before text reaches the model or the logs; minimum-permission GitHub token (`python -m src.check_tokens`, 14/14)
- [x] Prompt-injection test cases (orders hidden in an issue, a code comment, a CI log): docs/security.md
- [x] Whole system starts with one `docker compose up` (app, Neo4j, Qdrant, Ollama) *(checked on the Mac with the Mac's Ollama; the bundled Ollama is checked on the server)*
- [x] GitHub Actions workflow that runs the tests on every push *(first run passed: lint, 485 tests, image build)*
- [ ] Live deployment with a public link *(needs decision: host with enough memory for the local model)*
- [ ] README that lets someone run the project on a fresh machine

