"""Read-only views for the UI: the code behind a citation, the graph around it, the state
of the services, the audit log and the benchmark results.

Nothing here writes anything. Paths are checked so only .py files inside a repository's
clone can be read.
"""

import json
import re
from pathlib import Path

from eval.report import summarize

CONTEXT = 3  # lines shown before and after a citation
SAFE_PATH = re.compile(r"^[\w.-]+(/[\w.-]+)*\.py$")
AUDIT_LOG = Path("data/audit.jsonl")
RESULTS_DIR = Path("eval/results")
SETUP_ORDER = ["keyword", "vector", "graph", "agent"]


def read_lines(root: Path, path: str, start: int, end: int,
               context: int = CONTEXT) -> list[tuple[int, str]]:
    """Lines start..end of a .py file in the clone, with `context` lines around them."""
    if not SAFE_PATH.match(path) or ".." in path.split("/"):
        raise ValueError(f"not a .py path inside the repository: {path!r}")
    file = Path(root) / path
    if not file.is_file():
        raise ValueError(f"no such file: {path}")
    lines = file.read_text(encoding="utf-8").splitlines()
    first, last = max(1, start - context), min(len(lines), end + context)
    return [(n, lines[n - 1]) for n in range(first, last + 1)]


def permalink(repo: str, commit: str, path: str, start: int, end: int) -> str:
    lines = f"#L{start}" if start == end else f"#L{start}-L{end}"
    return f"https://github.com/{repo}/blob/{commit}/{path}{lines}"


def audit_tail(path: Path, limit: int) -> list[dict]:
    """The newest `limit` audit entries (already masked when written), newest first."""
    if not Path(path).exists():
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in reversed(lines[-limit:]) if line.strip()]


def graph_from_rows(rows: list[dict]) -> dict:
    """Nodes and edges from (cited function, linked function, kind, direction) rows."""
    nodes, edges = {}, []
    for row in rows:
        nodes[row["cited"]] = "cited"
        if row["other"] is None:
            continue
        nodes.setdefault(row["other"], "test" if row["kind"] == "tests" else "linked")
        a, b = (row["other"], row["cited"]) if row["incoming"] else (row["cited"], row["other"])
        edge = {"from": a, "to": b, "kind": row["kind"]}
        if edge not in edges:
            edges.append(edge)
    return {"nodes": [{"id": i, "role": r} for i, r in nodes.items()], "edges": edges}


def _newest(folder: Path, pattern: str) -> Path | None:
    files = sorted(Path(folder).glob(pattern), key=lambda p: p.name)
    return files[-1] if files else None


def results_summary(folder: Path = RESULTS_DIR) -> dict:
    """Summary per setup and must-cite recall per question kind, from the newest results."""
    files = [f for f in (_newest(folder, "baselines-*.json"),
                         _newest(folder, "agent-????-??-??.json")) if f]
    rows = []
    for file in files:
        rows += [{"setup": "agent", **r} for r in json.loads(file.read_text())]
    setups = [s for s in SETUP_ORDER if any(r["setup"] == s for r in rows)]
    kinds = list(dict.fromkeys(r["kind"] for r in rows))
    return {
        "setups": [{"setup": s, **summarize([r for r in rows if r["setup"] == s])}
                   for s in setups],
        "by_kind": {k: {s: summarize([r for r in rows if r["setup"] == s and r["kind"] == k])
                        ["must_cite_recall"] for s in setups} for k in kinds},
        "files": [f.name for f in files],
    }


GRAPH = """
UNWIND $places AS place
MATCH (f:Function {repo: $repo, path: place.path})
WHERE f.start_line <= place.line AND place.line <= f.end_line AND NOT f:Test
WITH DISTINCT f LIMIT 6
CALL (f) {
    MATCH (n:Function)-[:CALLS]->(f) WHERE NOT n:Test
    RETURN n.id AS other, 'calls' AS kind, true AS incoming LIMIT 4
    UNION
    MATCH (f)-[:CALLS]->(n:Function) RETURN n.id AS other, 'calls' AS kind, false AS incoming
    LIMIT 4
    UNION
    MATCH (n:Test) WHERE (n)-[:TESTS]->(f) OR (n)-[:CALLS]->(f)
    RETURN n.id AS other, 'tests' AS kind, true AS incoming LIMIT 3
    UNION
    RETURN null AS other, 'none' AS kind, false AS incoming
}
RETURN f.id AS cited, other, kind, incoming
"""

COUNTS = """
MATCH (f:Function {repo: $repo})
WITH count(f) AS functions, sum(CASE WHEN f:Test THEN 1 ELSE 0 END) AS tests,
     sum(CASE WHEN f.summary IS NOT NULL THEN 1 ELSE 0 END) AS summaries
OPTIONAL MATCH (:Function {repo: $repo})-[c:CALLS]->()
RETURN functions, tests, summaries, count(c) AS calls
"""


def parse_citation(citation: str) -> dict:
    path, lines = citation.rsplit(":", 1)
    return {"path": path, "line": int(lines.split("-")[0])}


class LiveInfo:
    """The views above over the real clones, Neo4j, Qdrant and Ollama."""

    def __init__(self, driver, qdrant, settings, repo_entries: list[dict]):
        from src.ingestion.clone import clone_path

        self.driver, self.qdrant, self.settings = driver, qdrant, settings
        self.commits = {e["name"]: e["commit"] for e in repo_entries}
        self.clone_path = clone_path

    def code(self, repo: str, path: str, start: int, end: int) -> dict:
        return {"repo": repo, "path": path, "start": start, "end": end,
                "lines": read_lines(self.clone_path(repo), path, start, end),
                "url": permalink(repo, self.commits[repo], path, start, end)}

    def graph(self, repo: str, citations: list[str]) -> dict:
        places = [parse_citation(c) for c in citations if ".py:" in c]
        records, _, _ = self.driver.execute_query(GRAPH, repo=repo, places=places)
        return graph_from_rows([r.data() for r in records])

    def status(self) -> dict:
        return {"services": self._services(), "repos": [self._repo(r) for r in self.commits]}

    def _services(self) -> dict:
        import urllib.request

        checks = {}
        try:
            self.driver.verify_connectivity()
            checks["neo4j"] = True
        except Exception:
            checks["neo4j"] = False
        try:
            self.qdrant.get_collections()
            checks["qdrant"] = True
        except Exception:
            checks["qdrant"] = False
        try:
            url = f"{self.settings.ollama_url}/api/tags"
            with urllib.request.urlopen(url, timeout=3) as reply:
                models = [m["name"] for m in json.loads(reply.read())["models"]]
            checks["ollama"] = self.settings.llm_model in models
        except Exception:
            checks["ollama"] = False
        checks["model"] = self.settings.llm_model
        return checks

    def _repo(self, repo: str) -> dict:
        from src.ingestion.embed import COLLECTION, repo_filter

        records, _, _ = self.driver.execute_query(COUNTS, repo=repo)
        try:
            vectors = self.qdrant.count(COLLECTION, count_filter=repo_filter(repo)).count
        except Exception:
            vectors = None
        return {"repo": repo, "commit": self.commits[repo], **records[0].data(),
                "vectors": vectors}

    def audit(self, limit: int) -> list[dict]:
        return audit_tail(AUDIT_LOG, limit)

    def results(self) -> dict:
        return results_summary(RESULTS_DIR)

