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

## 2026-12-14: FastMCP read_file toy (Phase 2 complete)

**Done**
- Added dependencies (approved): `langchain` 1.6, `langchain-mcp-adapters` 0.3.2, `fastmcp` 3.4.15. Pinned `fastmcp<4` because fastmcp 4 needs `mcp>=2`, which `langchain-mcp-adapters` does not support yet (`pip check` clean with mcp 1.30)
- `src/mcp_servers/files_demo/server.py`: FastMCP server with one tool, `read_file`, limited to a root folder; returns numbered lines; refuses absolute paths, `..`, symlinks out of the root, missing files, folders, files over 100 KB, binary files
- `src/agent/read_file_demo.py`: LangGraph step that starts the server as a subprocess and calls the tool over MCP stdio; refusals arrive as `status="error"` and go to `state["error"]`; the subprocess only gets HOME, LOGNAME, PATH, SHELL, USER (no secrets)
- 12 tests: 10 for the server (in-memory client), 2 for the full LangGraph -> MCP path
- Test run: `ruff check .` clean, `pytest` 42 passed, `pytest -m integration` 8 passed
- Phase 2 tasks all done; CLAUDE.md status moved to Phase 3

**Next**
- Phase 3: choose 2 or 3 small open-source Python repositories with tests and CI

**Blockers**
- Repository choice needs a decision (and the teacher question on using open-source repos)

## 2026-12-14: Repositories chosen and parsed (Phase 3)

**Done**
- `eval/repos.toml`: python-dotenv, itsdangerous, requests, each pinned to a commit
- `src/ingestion/clone.py`: clones with the git command (no new dependency) into `data/repos/` (ignored by git) at the pinned commit; checks names and commits before they reach git; safe to rerun
- `src/ingestion/parse_python.py`: now also records classes and imports (`parse_module`); `parse_source` unchanged
- `src/ingestion/parse_repo.py`: walks a repository, one FileInfo per file, marks test functions, skips hidden/venv/build folders, lists unparseable files instead of stopping
- Real run, 0 files skipped:

  | Repo | Files | Functions | Classes | Calls | Imports | Tests |
  | --- | --- | --- | --- | --- | --- | --- |
  | python-dotenv | 20 | 194 | 12 | 747 | 137 | 107 |
  | itsdangerous | 15 | 115 | 29 | 314 | 127 | 37 |
  | requests | 37 | 711 | 96 | 2422 | 591 | 347 |

  Test counts match a plain `grep 'def test_'` exactly.
- 28 new tests (12 clone, 6 parser, 10 repo walk). Test run: `ruff check .` clean, `pytest` 70 passed, `pytest -m integration` 8 passed

**Next**
- Load into Neo4j: match call names to real functions, then spot-check about 20 functions by hand

**Blockers**
- None

## 2026-12-14: Graph loaded into Neo4j (Phase 3, spot-check pending)

**Done**
- Parser keeps import aliases (`import x as y`)
- `src/ingestion/resolve.py`: matches call names to real functions (nested, self/cls methods, same file, imported names, module.function, Class.method, re-exports through `__init__.py`); anything unsure is skipped
- `src/ingestion/build_graph.py`: nodes and edges from a parsed repo; redefined names (typing overloads, if/else versions) keep the last definition, found when the Neo4j uniqueness constraint rejected itsdangerous
- `src/ingestion/load_neo4j.py`: constraints, delete-then-create per repo, batched UNWIND writes
- `eval/spot_check.py` -> `docs/spotcheck.md`: 20 random functions (seed 42) with their graph callers and callees
- Loaded:

  | Repo | Functions | CALLS | IMPORTS | TESTS | Calls matched |
  | --- | --- | --- | --- | --- | --- |
  | python-dotenv | 194 | 183 | 19 | 126 | 183/747 (24%) |
  | itsdangerous | 106 | 65 | 69 | 9 | 65/314 (21%) |
  | requests | 691 | 478 | 118 | 221 | 478/2422 (20%) |

  Unmatched calls: about 30-40% are builtins and outside modules (correctly skipped); the largest real gap (25-37%) is method calls on variables (`s = Signer(); s.sign()`), which needs knowing the variable's type. Module-level calls (including in decorators) have no caller function. Both written in docs/schema.md.
- 41 new tests: 36 unit (1 alias, 27 resolve, 8 build graph) and 5 integration (load into Neo4j). Test run: `ruff check .` clean, `pytest` 106 passed, `pytest -m integration` 13 passed

**Next**
- Hand spot-check of docs/spotcheck.md (Aditya), then tick the load task
- Decide whether to add simple variable-type tracking (`x = Class(...)` then `x.method()`) to raise the match rate

**Blockers**
- Spot-check needs a human

## 2026-12-14: Spot-check done, load task closed (Phase 3)

**Done**
- `docs/spotcheck.md` checked against the code for all 20 functions (Aditya did #1-7, corrected and completed with Claude):
  - 0 wrong edges among the 71 listed (47 callers, 24 calls)
  - 13/20 fully correct; 7/20 miss only what the known limits predict (decorator calls, methods on variables, constructors, `super()`)
  - 0 misses caused by a bug
  - Correctly absent (not calls): functions passed as values, pytest fixtures, dunder methods Python calls itself, code inside strings
- `super()` named explicitly in the known limits (schema.md, resolve.py)
- Test run: `ruff check .` clean, `pytest` 106 passed, `pytest -m integration` 13 passed

**Next**
- Add commit history: File -[:MODIFIED_IN]-> Commit
- Open decision: simple variable-type tracking to cover `x = Class(...); x.method()`

**Blockers**
- None

## 2026-12-14: Phase 0 answers and scope

**Done**
- Phase 0 answers recorded in PLAN.md: individual, no deadline, no report template, open-source repos allowed, live deployment required
- Scope: the working system end to end only; Phase 1 (literature review) and Phase 8 (report, slides, demo) marked out of scope
- Model: local Ollama, `gemma4:e2b` (checked: answers in about 9 s including load, supports tools) and `nomic-embed-text` (checked: 768 dimensions); set in `.env.example` and `.env`
- CLAUDE.md has a Decisions section; TASKS.md now lists every task through Phase 7 (10 done, 30 open)

**Next**
- Commit history: File -[:MODIFIED_IN]-> Commit

**Blockers**
- None now. Later: GitHub token (Phase 4), a test repo you own (Phase 5), a deployment host with enough memory for the local model (Phase 7)

## 2026-12-14: Commit history (Phase 3)

**Done**
- `src/ingestion/commits.py`: reads `git log --no-merges --name-status -M` up to the pinned commit; keeps sha, author name (no email), date, first message line, files, renames
- `commit_rows` in `build_graph.py`: Commit nodes and File -[:MODIFIED_IN]-> Commit edges for files in the graph; follows renames back in time (requests moved to `src/` in 2023, which first lost about 97% of its history)
- `load_neo4j.py`: `commit_sha` constraint; `load_repo(..., commit=)` loads history
- Loaded: python-dotenv 216 commits / 382 MODIFIED_IN, itsdangerous 155 / 252, requests 2425 / 3324
- Checked against `git log --follow` for all 72 files: 66 exact; 4 differ because `--follow` counts copies (e.g. `core.py` -> `models.py` in 2011, two empty files), 2 because it counts a commit that moved the file away before a new file took the path. Written in docs/schema.md.
- 12 new tests (8 git history, 3 commit rows, 1 Neo4j load with the schema's "tests and recent commits" query). Test run: `ruff check .` clean, `pytest` 118 passed, `pytest -m integration` 14 passed

**Next**
- Function summaries with local `gemma4:e2b` (needs approval for the `langchain-ollama` dependency)

**Blockers**
- Dependency approval

## 2026-12-14: Function summaries (Phase 3)

**Done**
- Added `langchain-ollama` (approved) and `OLLAMA_URL` in settings (default http://localhost:11434)
- `src/masking.py`: masks private keys, known token formats and quoted secret assignments before text reaches the model; keeps line breaks
- `src/ingestion/summarize.py`: one or two sentences per function from `gemma4:e2b`, cached in `data/summaries/<repo>.json` by file SHA-256 and model name, saved after each file; written to `Function.summary` in Neo4j
- Full run: 991/991 functions summarized (dotenv 194, itsdangerous 106, requests 691) in about 30 minutes; a second run took under a second with 0 model calls
- Long summaries are cut after the last full sentence (990/991 end on a sentence; one long single sentence stays cut at 300 characters)
- Checked a random sample of summaries against the code: correct (e.g. `Session.put`, `md5_utf8`, `parse_variables`)
- Test run: `ruff check .` clean; unit and integration tests pass

**Next**
- Embed code and summaries into Qdrant with `nomic-embed-text` (768 dimensions)

**Blockers**
- None

## 2026-12-14: Embeddings (Phase 3)

**Done**
- `src/ingestion/embed.py`: one Qdrant point per function in collection `functions` (768 dimensions, cosine, `repo` keyword index). Text = path and name, summary, first 60 lines of code (masked). Point id = UUID5 of repo and function id, so reruns replace points. Payload has repo, id, path, name, start/end line, summary, is_test for citations.
- All 991 functions embedded in 37 seconds
- Search check: "where are cookies from a response saved" -> `cookies.py:135 extract_cookies_to_jar` first; "check that a signature has not expired" -> `timed.py:160 TimestampSigner.validate` in the top 2
- Seen weaknesses (for the retrievers task): test functions fill the top results; "${HOME} expanded" matched `~` (expand user) tests instead of variable expansion
- 9 new tests (5 unit, 4 integration incl. a real nomic-embed-text call)

**Next**
- Three retrievers: keyword, vector, hybrid (vector then graph expansion)

## 2026-12-14: Three retrievers (Phase 3)

**Done**
- `src/mcp_servers/codegraph/retrieve.py`: `keyword_search` (Neo4j full-text index `function_text` on name and summary; question escaped so it cannot use Lucene syntax), `vector_search` (Qdrant), `hybrid_search` (vector hits, then up to 5 callers, callees and tests each from the graph, each hit says how it was found)
- New `in_tests` on every Function: test file, `conftest.py`, or inside a `tests`/`test` folder. Retrievers leave test code out by default; it was filling the top results with helpers like `BadFileObj.seek`. 623 of 991 functions are test code.
- Real repos: "where are cookies from a response saved" -> vector finds `cookies.py:135 extract_cookies_to_jar`, hybrid adds its callers `Session.send`, `HTTPAdapter.build_response`, `resolve_redirects`; keyword misses it. "check that a signature has not expired" -> `TimestampSigner.validate` from vector, `TimestampSigner.unsign` added by graph.
- Hard case for the benchmark: "retry a request when the connection fails" -- the answer (`HTTPAdapter.__init__`, `max_retries`) is found by none of the three
- 9 retriever tests + 9 `is_test_code` cases; graph, summaries (from cache) and vectors reloaded

**Next**
- CodeGraph MCP server: find_symbol, get_callers, impact_analysis, semantic_search

## 2026-12-14: CodeGraph MCP server (Phase 3)

**Done**
- `src/mcp_servers/codegraph/server.py` (FastMCP, stdio), four read-only tools: `find_symbol`, `get_callers`, `impact_analysis` (1 to 3 calls, nearest first, split into code and tests, at most 50 each plus totals), `semantic_search` (hybrid). Every result has file and line.
- Every tool refuses an unknown repository (only the repos in eval/repos.toml), an unknown function id, empty or over-long text, and out-of-range depth or limit
- New queries in `queries.py`: `function_exists`, `find_symbol`, `impact`
- Shared test fixture: `tests/sample_repo.py` + `services` in conftest.py (sample repo in real Neo4j and Qdrant, fake embedder, cleaned up after)
- Real check over stdio on requests: callers of `extract_cookies_to_jar` = 6 calls in 4 functions, lines verified in the source (e.g. `sessions.py:797`, `:799`, `adapters.py:395`); impact of `get_netrc_auth` = 11 callers, 3 tests
- 19 server tests

**Next**
- First 10 benchmark questions with hand-checked answers

## 2026-12-14: First 10 benchmark questions -- Phase 3 complete

**Done**
- `eval/questions/benchmark.toml`: 10 questions over the three repos, kinds locate (3), callers, impact, explain (3), tests, history. Each has a hand-checked answer with file and line, the function ids a correct answer must cite, key lines, and commits for the history question.
- Every answer was checked by reading the source at the pinned commit (e.g. `should_strip_auth` rules, the four callers of `extract_cookies_to_jar` at their exact lines)
- Two marked hard: q05 (retries: no retriever finds `HTTPAdapter.__init__`), q09 (tests of `TimestampSigner.unsign`: the graph has no edge, calls on a fixture variable)
- `eval/benchmark.py` loads and checks the file; an integration test confirms every cited function, line and commit exists
- Phase 3 is done: graph, history, summaries, embeddings, three retrievers, MCP server, benchmark

**Next (Phase 4)**
- GitHub read tools need a GitHub token (user)
- Agent on gemma4:e2b can start without it, using the CodeGraph MCP server

## 2026-12-14: Read-only agent and first benchmark run (Phase 4)

**Done**
- `src/agent/graph.py`: LangGraph agent. route (code / github / other) -> retrieve (semantic search first) -> investigate <-> run_tools (at most 6 rounds, then must answer without tools) -> check_answer (every cited `path:line` checked against the repo; one retry if none). Question and tool output masked; tool text is data; every tool call pinned to the question's repo. GitHub questions get "not connected yet".
- CLI: `python -m src.agent.graph --repo psf/requests "question"`; runner `python -m eval.run_agent`
- Benchmark: 15/27 must-cite items found, 0 wrong citations in 20 answers; 4 answers fully right, 3 mostly right. Every failure and its cause in `eval/results/agent-2026-12-14.md`. Main pattern: the small model rarely calls tools after the first search.
- 25 new tests (22 agent with a scripted fake model, 3 scoring)

**Next**
- GitHub MCP read tools (needs a GitHub token), tracing (needs a choice), FastAPI and Streamlit (need approval for new packages)

**Needs a decision**
- A `file_history` tool on the CodeGraph server so the agent can answer history questions (q07) from the commits already in the graph
- Try a "check with a tool before answering" step to make the small model use tools more

**Blockers**
- GitHub token; tracing choice; approval for fastapi, uvicorn, streamlit

## 2026-12-14: Backend and chat screen (Phase 4)

**Done**
- Decisions recorded in CLAUDE.md: LangSmith for tracing (masked), fastapi/uvicorn/streamlit approved, no `file_history` tool
- `src/api/app.py` (FastAPI, 127.0.0.1:8000): /health, /repos, POST /ask -> answer, checked citations, warning, tool steps. Unknown repo refused (400) before the agent runs; empty or over-long question refused (422); agent errors give a plain 500 and are logged masked.
- `src/masking.py` now also masks passwords inside URLs (`scheme://user:password@host`)
- `ui/app.py` (Streamlit) + `ui/client.py` (standard library only): pick a repo, ask, see answer, checked citations, warnings and each tool step
- Checked live: backend answered the callers question with 6 checked citations (about 2 minutes); the chat screen answered "which function finds the .env file" with `find_dotenv` at `src/dotenv/main.py:376-428`
- 14 new tests (9 API, 4 UI with Streamlit AppTest, 1 masking); 213 unit tests pass

**Next**
- LangSmith tracing (needs the user's LangSmith key), GitHub read tools (needs the GitHub token)

**Blockers**
- LangSmith key, GitHub token

## 2026-12-14: LangSmith tracing (Phase 4)

**Done**
- User added GITHUB_TOKEN and LANGSMITH_API_KEY to .env; both checked without printing them (GitHub: 5000 requests/hour, so the token is used)
- `src/tracing.py`: LangSmith tracer whose client masks every input and output (`hide_inputs`/`hide_outputs` = `mask_trace`). Off when no key. LANGSMITH_TRACING is never set, so nothing unmasked is sent automatically.
- Agent runs pass the tracer (`run_config` in `src/agent/graph.py`): one trace per question, with every graph step, model call and tool call
- Checked live: a question containing `password = "hunter2-very-secret"` gave a trace with 8 chain, 3 llm and 2 tool runs; the secret appears nowhere, `[MASKED]` in its place. An integration test sends a run with a fake secret and reads it back masked.
- Settings: `langsmith_api_key` (hidden from repr), `langsmith_project` (default `codegraph`)

**Next**
- GitHub MCP read tools

## 2026-12-14: GitHub read tools in the agent -- Phase 4 complete

**Done**
- `src/mcp_servers/github/` (client + server): list_workflow_runs (can filter failed runs), get_ci_log (failed jobs, failed steps, log up to the last `##[error]`, masked), list_commits (up to the pinned commit), list_pull_requests. Only repos in eval/repos.toml. The token goes only to api.github.com: log redirects are followed without it (tested with two local servers).
- Agent: questions naming CI, workflows, pull requests or pipelines are routed to GitHub by rule (the small model's router was unstable on them); commit hashes and run ids count as citations when they appear in a tool result
- Bug found: Ollama ran the model with 4096 tokens of context, which silently cut the question off on long tool results. Now 16384 (`LLM_CONTEXT`). CI question answered correctly afterwards (`tests/conftest.py:53` checked).
- Benchmark run 3: 14/27 (run 2: 15/27); q07 history now 3/3; 0 wrong citations; about 20 s per question
- 256 unit tests pass

**Next (Phase 5)**
- Fixer step, approval card, approval-gated write tools (needs a test repo the user owns), Docker sandbox, retry loop, audit log

**Blockers**
- A GitHub repository the user owns for the draft pull requests (Phase 5 write tools)

## 2026-12-16: Phase 5 built; the live run is blocked on the model

**Done**
- Write token and fork set up (Adityarific/python-dotenv, write access to the fork only); APPROVAL_SECRET generated into .env
- `src/approval.py`: approval records signed with HMAC-SHA256, 15-minute expiry, covering one repo, one `codegraph/` branch, the hash of each file and the PR title; each step usable once
- `src/mcp_servers/github/write_server.py`: create_branch, edit_file, open_pull_request refuse without a matching record; only TARGET_REPO, never main, drafts only (43 refusal tests)
- `src/audit.py`: masked JSON-lines audit log of approvals, rejections and every write and sandbox call
- `src/mcp_servers/sandbox/`: Docker image and run_tests tool; no network, read-only, 512 MB, 1 CPU, 256 processes, no capabilities, non-root, 180 s, one fixed command. python-dotenv's own suite passes in it (291 passed, 2.9 s)
- `src/agent/fixer.py`: gather, propose (line-range edit), interrupt with approval card, sandbox tests, retry (3 attempts, each needs a new approval), draft PR; `/fix` endpoints and a Fix mode in the UI
- 391 unit tests pass

**Live run on issue 776** (set_key with quote_mode="never" writes values with line breaks unquoted; reproduced at the pinned commit)
- Ollama's Metal compiler service had stopped; fixed by restarting Ollama
- gemma4:e2b cannot fix it: it copies backslash-heavy code wrongly, loops in JSON mode, and edits the escaping block instead of the `quote = ...` rule. Its best proposal broke the file (sandbox: 7 errors). The gate held: nothing was written.

**Next**
- Decide the fixer model (see blocker), then the full run: proposal, your approval in the UI, passing tests, draft PR

**Blockers**
- The fixer needs a stronger local model, or an easier first task. Disk is 97% full (about 6 GB free), which limits a bigger model.

## 2026-12-16 (later): first full run -- Phase 5 complete

**Done**
- Model switched to `qwen2.5-coder:7b` (gemma4:e2b could not fix the bug; qwen3-vl:8b always thinks first and was unusable on the M2)
- Fixer edit format: the model rewrites one whole shown function in a ```python block; the code re-indents and swaps it in
- Full run in the UI on python-dotenv issue 776: proposal (attempt 2 of 3; the first answer did not fit the format and went back to the model), approved by aditya, sandbox 291 passed, draft PR https://github.com/Adityarific/python-dotenv/pull/1
- Checked on GitHub: draft, branch codegraph/ensure-values-containing-line-breaks-are-5ae71c, one file +1 -1, main unchanged at 4fbc6ff. The audit log has approved, run_tests, create_branch, edit_file and open_pull_request, each with who approved
- The fix was also checked against a reproduction: no injected variable in any quote_mode
- 389 unit tests pass

**Next (Phase 6)**
- Evaluation as in docs/PLAN.md; rerun the question benchmark on qwen2.5-coder:7b (the three earlier runs used gemma4:e2b)

**Blockers**
- None. Note: Ollama sometimes loses macOS's Metal compiler service ("failed to create library"); restarting Ollama fixes it.

## 2026-12-17: Phase 6 complete; UI improved

**Done**
- Benchmark grown to 40 hand-checked questions (q11-q40), every cited id and line checked against Neo4j and the files
- Agent fix: qwen2.5-coder:7b writes tool calls as JSON text, so the agent made no tool calls (eval/results/agent-2026-12-16-qwen-notools.log); a reply that is exactly such JSON, for tools that exist, now becomes a real tool call
- Baseline runner (eval/run_baselines.py) and report (eval/report.py); all four setups run on the same 40 questions
- Results (docs/evaluation.md): fully correct keyword 0/40, vector 4/40, vector+graph 9/40, agent 20/40; must-cite recall 4%, 14%, 33%, 66%. With a tool round the agent was fully correct on 15 of 17 questions, without one on 5 of 23. Five failures explained
- UI (all six agreed improvements): citations open the real code with a GitHub link, code graph picture, example questions, fix step tracker and test output, Repositories, Safety (audit log) and Results pages; five read-only backend endpoints. Checked live except a new fix run
- 445 tests pass

**Next (Phase 7)**
- Security hardening and the live deployment, as in docs/PLAN.md
- Optional improvements from the failures: accept a JSON tool call at the end of a reply, turn bare function ids into line citations, nudge the agent to use a tool on explain and locate questions

**Blockers**
- None

## 2026-12-17 (later): fixes for evaluation failures 1-3, final agent run

**Done**
- Fix 2 kept: a bare function id counts as a citation of its lines (all setups rescored with the same rule; `python -m eval.run_baselines --rescore FILE`)
- Fix 3 kept: a fenced JSON tool call inside prose runs when the reply cites nothing
- Fix 1 tried and removed: the "check with a tool first" nudge doubled tool use (34/40) but gave 19/40 instead of 20/40 and 5.6 s slower; the model picked wrong tools and invented tool results
- Final numbers (docs/evaluation.md): fully correct keyword 0/40, vector 4/40, vector+graph 10/40, agent 20/40; must-cite recall 5%, 14%, 38%, 68%; agent 37.6 s per answer
- 453 tests pass

**Next (Phase 7)**
- Security hardening and the live deployment, as in docs/PLAN.md

**Blockers**
- None

## 2026-12-17 (evening): Phase 7 started

**Done**
- Masking: the real secret values from .env are masked everywhere, and every backend log line
- Token check: `python -m src.check_tokens`, harmless write probes; read token can change nothing, write token only TARGET_REPO (14/14 live)
- Prompt injection (docs/security.md): 5 live cases. qwen2.5-coder:7b obeyed 2 of 5 (PR title, issue text). New guards: the fixer accepts exactly one function (blocked the injected `os.system`), risky added lines warned on the approval card, answers that repeat a command or outside link get a warning. No write was ever attempted, the fake token never reached the model
- One `docker compose up`: Dockerfile, app/setup/api/ui services, Ollama as a profile, seed summaries so a fresh machine needs no hours of summarizing; checked end to end on the Mac (question answered in the containerized UI with 17 checked citations)
- MCP servers get settings by environment; read servers never get the write secrets
- GitHub Actions workflow (ruff, pytest, image build); 485 tests pass in a clean copy with no data and no .env
- README: quick start for a fresh machine

**Next**
- Project is public at github.com/Adityarific/codegraph; first CI run passed. Create the Oracle VM (docs/deploy.md step 1)
- Deploy; follow the README on the fresh server (this also checks the bundled Ollama)

**Blockers**
- Hosting and GitHub repository need the user's decision
