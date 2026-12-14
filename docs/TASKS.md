# Tasks

Coding tasks taken from the Phase 2 and Phase 3 checkboxes in [PLAN.md](PLAN.md).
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
- [ ] Add commit history so each file links to the commits that changed it
- [ ] Summarize each function with a cheap model, cached by file hash
- [ ] Embed code chunks and summaries into Qdrant
- [ ] Build three retrievers: keyword, vector, hybrid (vector then graph expansion)
- [ ] Expose `find_symbol`, `get_callers`, `impact_analysis`, `semantic_search` as the CodeGraph MCP server
- [ ] Write the first 10 benchmark questions with hand-checked answers
