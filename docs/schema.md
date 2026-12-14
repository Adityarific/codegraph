# CodeGraph graph schema

One repository becomes one graph in Neo4j. Every code node keeps its file path and line
numbers, so any answer built from the graph can cite file and line.

```
(:File)-[:CONTAINS]->(:Class)-[:CONTAINS]->(:Function)
(:File)-[:CONTAINS]->(:Function)
(:Function)-[:CALLS {line}]->(:Function)
(:File)-[:IMPORTS {line}]->(:File)
(:Test)-[:TESTS]->(:Function)
(:File)-[:MODIFIED_IN]->(:Commit)
```

## Nodes

| Label | Key (`id`) | Properties | Example `id` |
| --- | --- | --- | --- |
| File | repo-relative path | `path`, `hash` (content hash, for caching summaries) | `src/store.py` |
| Class | `path::Name` | `name`, `path`, `start_line`, `end_line` | `src/store.py::Store` |
| Function | `path::qualified_name` | `name`, `path`, `start_line`, `end_line`, `summary` (from the local model), `in_tests` (test file, `conftest.py`, or inside a `tests`/`test` folder) | `src/store.py::Store.save` |
| Test | same as Function | a Function that is a test also gets the `Test` label | `tests/test_store.py::test_save` |
| Commit | full SHA | `sha`, `message`, `author`, `date` | `5b64e5a…` |

- `qualified_name` is what `src/ingestion/parse_python.py` already produces: `run`, `Store.save`, `outer.inner`.
- A test is a function named `test_*` inside a file named `test_*.py` or `*_test.py`. It keeps the `Function` label and gets `Test` as a second label, so it can still be found by name.

## Relationships

| Type | From → To | Properties | Meaning |
| --- | --- | --- | --- |
| CONTAINS | File → Class, File → Function, Class → Function | none | Where something is defined (structural, needed for citations) |
| CALLS | Function → Function | `line` | A call inside the caller's body, at that line |
| IMPORTS | File → File | `line` | An import of another module **in the same repository** |
| TESTS | Test → Function | none | The test calls this function directly |
| MODIFIED_IN | File → Commit | none | This commit changed the file |

## Rules and known limits

- **Only resolved calls become edges.** `print`, `os.path.join` and other calls outside the repository get no CALLS edge. Matching a call name to a function (`self.save` → `Store.save`) is done in Phase 3, and calls it cannot match are skipped, not guessed.
- **Module-level calls have no caller.** CALLS links two functions, so a call made at module level (including inside a decorator, e.g. `@click.option(default=f())`) is not in the graph. Calls on variables (`obj.save()`), inherited methods (including `super().method()`) and constructors are not matched either (see `src/ingestion/resolve.py`).
- **Redefined names keep the last definition.** `@typing.overload` stubs and `if`/`else` versions of the same function become one node: the last one, as in Python.
- **MODIFIED_IN follows renames, not copies.** History comes from `git log --no-merges --name-status -M` up to the pinned commit; when a file was renamed, its older commits under the old name still link to it. Copies (a new file split off an old one) start their own history. Checked against `git log --follow` on all 72 files: 66 match exactly; the other 6 differ only because `--follow` also counts copies, or a commit that moved a file away before a new file took its path. Merge commits are skipped.
- **External imports are not nodes.** A file's imports of outside packages are stored as a list property `external_imports` on the File.
- **TESTS is a heuristic.** It only sees direct calls from the test, so a function reached through helpers or fixtures is missed. The evaluation reports this limit.
- **One graph per repository.** Every node also has a `repo` property (`owner/name`), and each `id` is unique within a repo.

## Constraints

```cypher
CREATE CONSTRAINT file_id     IF NOT EXISTS FOR (n:File)     REQUIRE (n.repo, n.id) IS UNIQUE;
CREATE CONSTRAINT class_id    IF NOT EXISTS FOR (n:Class)    REQUIRE (n.repo, n.id) IS UNIQUE;
CREATE CONSTRAINT function_id IF NOT EXISTS FOR (n:Function) REQUIRE (n.repo, n.id) IS UNIQUE;
CREATE CONSTRAINT commit_sha  IF NOT EXISTS FOR (n:Commit)   REQUIRE (n.repo, n.sha) IS UNIQUE;
// Keyword search over names and summaries (keyword retriever)
CREATE FULLTEXT INDEX function_text IF NOT EXISTS FOR (n:Function) ON EACH [n.name, n.summary];
```

Vectors are not in Neo4j: each Function has one point in the Qdrant collection `functions` (768 numbers from `nomic-embed-text`), whose payload repeats the id, path, lines, summary, `is_test` and `in_tests`.

## Example queries (used by the CodeGraph MCP server)

The server is `src/mcp_servers/codegraph/server.py`; its queries are in `queries.py` and `retrieve.py`. `find_symbol` matches a whole name or the last part of a qualified name (`send` finds `Session.send`). `impact_analysis` uses `min(length(path))` as the distance and splits the result into code and test code (`in_tests`).

Who calls a function (`get_callers`):
```cypher
MATCH (caller:Function)-[c:CALLS]->(f:Function {repo: $repo, id: $id})
RETURN caller.id AS function_id, caller.path AS path, c.line AS line
ORDER BY path, line
```
Implemented in `src/mcp_servers/codegraph/queries.py`.

What a change could break (`impact_analysis`): everything that reaches the function in up to 3 calls, and the tests among them:
```cypher
MATCH (caller:Function)-[:CALLS*1..3]->(f:Function {repo: $repo, id: $id})
RETURN DISTINCT caller.id, caller.path, caller.start_line, caller:Test AS is_test
```

Which tests cover a function, and the last commits that touched its file:
```cypher
MATCH (file:File)-[:CONTAINS*1..2]->(f:Function {repo: $repo, id: $id})
OPTIONAL MATCH (file)-[:MODIFIED_IN]->(c:Commit)
WITH f, c ORDER BY c.date DESC
WITH f, collect(c.sha)[..5] AS recent_commits
OPTIONAL MATCH (t:Test)-[:TESTS]->(f)
RETURN collect(t.id) AS tests, recent_commits
```
