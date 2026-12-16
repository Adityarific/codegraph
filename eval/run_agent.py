"""Run the agent on every benchmark question and record what it cited.

Usage: python -m eval.run_agent     (needs Neo4j, Qdrant, Ollama)

For each question it records the answer, the checked citations, the tool rounds, the
time taken, and which of the functions (or commits) the answer must cite it did cite.
Results go to eval/results/agent-<date>.json. Correctness of the wording is judged by
reading the answers; this score only checks the citations.
"""

import asyncio
import json
import time
from datetime import date
from pathlib import Path

from eval.benchmark import Question, load_questions

RESULTS_DIR = Path("eval/results")
FUNCTION_LINES = """
UNWIND $ids AS id
MATCH (f:Function {repo: $repo, id: id})
RETURN f.id AS id, f.path AS path, f.start_line AS start, f.end_line AS end
"""


def _cites(citation: str, path: str, start: int, end: int) -> bool:
    cited_path, lines = citation.rsplit(":", 1)
    first, _, last = lines.partition("-")
    first, last = int(first), int(last or first)
    return cited_path == path and first <= end and last >= start


def score(q: Question, answer: str, citations: list[str],
          functions: dict[str, tuple[str, int, int]]) -> tuple[list[str], list[str]]:
    """(cited, not cited) among the functions and commits the question must cite."""
    found, missing = [], []
    for function_id in q.must_cite:
        path, start, end = functions[function_id]
        hit = any(_cites(c, path, start, end) for c in citations)
        (found if hit else missing).append(function_id)
    for sha in q.commits:
        (found if sha[:7] in answer else missing).append(sha)
    return found, missing


def on_target(citations: list[str], functions: dict[str, tuple[str, int, int]]) -> int:
    """How many citations point inside one of the must-cite functions."""
    return sum(any(_cites(c, *place) for place in functions.values()) for c in citations)


def function_lines(driver, q: Question) -> dict[str, tuple[str, int, int]]:
    records, _, _ = driver.execute_query(FUNCTION_LINES, repo=q.repo, ids=q.must_cite)
    return {r["id"]: (r["path"], r["start"], r["end"]) for r in records}


async def run_all() -> list[dict]:
    from src.agent.graph import ask
    from src.config import load_settings
    from src.mcp_servers.codegraph.queries import connect

    results = []
    with connect(load_settings()) as driver:
        for q in load_questions():
            started = time.monotonic()
            state = await ask(q.question, q.repo)
            seconds = round(time.monotonic() - started, 1)
            citations = state.get("citations", [])
            functions = function_lines(driver, q)
            found, missing = score(q, state["answer"], citations, functions)
            results.append({
                "id": q.id, "kind": q.kind, "hard": q.hard, "route": state.get("route"),
                "seconds": seconds, "tool_rounds": state.get("steps", 0),
                "answer": state["answer"], "citations": citations,
                "bad_citations": state.get("bad_citations", []),
                "on_target_citations": on_target(citations, functions),
                "must_cite_found": found, "must_cite_missing": missing,
            })
            print(f"{q.id} {q.kind:8} {len(found)}/{len(found) + len(missing)} cited, "
                  f"{state.get('steps', 0)} tool rounds, {seconds}s", flush=True)
    return results


def main() -> None:
    results = asyncio.run(run_all())
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"agent-{date.today().isoformat()}.json"
    out.write_text(json.dumps(results, indent=2) + "\n")
    total = sum(len(r["must_cite_found"]) + len(r["must_cite_missing"]) for r in results)
    found = sum(len(r["must_cite_found"]) for r in results)
    print(f"\nmust-cite items found: {found}/{total}; saved to {out}")


if __name__ == "__main__":
    main()
