"""The CodeGraph MCP server: four read-only tools over the code graph and the vectors.

Usage: python -m src.mcp_servers.codegraph.server     (stdio; needs Neo4j, Qdrant, Ollama)

Tools:
- find_symbol: where a function or class is defined
- get_callers: who calls a function, with the line of each call
- impact_analysis: what reaches a function in up to 3 calls, split into code and tests
- semantic_search: hybrid search for a question (vector hits plus graph neighbours)

Every result carries the file and line so answers can cite them. Every tool checks its
input and refuses (ToolError) an unknown repository, an unknown function, empty or very
long text and out-of-range numbers. Nothing here writes to any database.
"""

from collections.abc import Callable
from dataclasses import asdict

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from neo4j import Driver
from qdrant_client import QdrantClient

from src.ingestion.embed import COLLECTION
from src.ingestion.parse_repo import is_test_code
from src.mcp_servers.codegraph import queries
from src.mcp_servers.codegraph.retrieve import hybrid_search

MAX_TEXT = 1000  # characters in a name or question
MAX_LIMIT = 10  # vector hits in semantic_search
MAX_IMPACT = 50  # callers and tests listed in impact_analysis (totals are given too)


def _check_text(text: str, what: str) -> str:
    text = text.strip()
    if not text:
        raise ToolError(f"refused: {what} is empty")
    if len(text) > MAX_TEXT:
        raise ToolError(f"refused: {what} is too long (over {MAX_TEXT} characters)")
    return text


def build_server(
    driver: Driver, client: QdrantClient, embed_query: Callable[[str], list[float]],
    repos: list[str], collection: str = COLLECTION,
) -> FastMCP:
    server = FastMCP("codegraph")

    def check_repo(repo: str) -> None:
        if repo not in repos:
            raise ToolError(f"refused: unknown repository {repo!r}; known: {', '.join(repos)}")

    def check_function(repo: str, function_id: str) -> None:
        check_repo(repo)
        _check_text(function_id, "function_id")
        if not queries.function_exists(driver, repo, function_id):
            raise ToolError(f"refused: no such function {function_id!r} (use find_symbol)")

    @server.tool
    def find_symbol(repo: str, name: str) -> list[dict]:
        """Find where a function or class is defined. `name` is a plain name such as
        `send` or a qualified one such as `Session.send`. Returns id, kind, path, lines."""
        check_repo(repo)
        found = queries.find_symbol(driver, repo, _check_text(name, "name"))
        return [{**row, "in_tests": is_test_code(row["path"])} for row in found]

    @server.tool
    def get_callers(repo: str, function_id: str) -> list[dict]:
        """List every function that calls `function_id` (an id like
        `src/requests/sessions.py::Session.send`), with the file and line of each call."""
        check_function(repo, function_id)
        return [asdict(c) for c in queries.get_callers(driver, repo, function_id)]

    @server.tool
    def impact_analysis(repo: str, function_id: str, depth: int = queries.MAX_DEPTH) -> dict:
        """What could break if `function_id` changes: every function that reaches it in
        1 to `depth` calls (at most 3), nearest first, split into code and tests."""
        check_function(repo, function_id)
        if not 1 <= depth <= queries.MAX_DEPTH:
            raise ToolError(f"refused: depth must be 1 to {queries.MAX_DEPTH}")
        found = queries.impact(driver, repo, function_id, depth)
        callers = [row for row in found if not row["in_tests"]]
        tests = [row for row in found if row["in_tests"]]
        return {
            "function_id": function_id,
            "callers": callers[:MAX_IMPACT], "callers_total": len(callers),
            "tests": tests[:MAX_IMPACT], "tests_total": len(tests),
        }

    @server.tool
    def semantic_search(repo: str, question: str, limit: int = 5) -> list[dict]:
        """Find the functions that best match a question in plain words, plus their
        callers, callees and tests from the graph. `via` says how each was found."""
        check_repo(repo)
        question = _check_text(question, "question")
        if not 1 <= limit <= MAX_LIMIT:
            raise ToolError(f"refused: limit must be 1 to {MAX_LIMIT}")
        hits = hybrid_search(driver, client, embed_query, repo, question, limit, collection)
        return [asdict(hit) for hit in hits]

    return server


def main() -> None:
    from langchain_ollama import OllamaEmbeddings

    from src.config import load_settings
    from src.ingestion.clone import load_repo_list

    settings = load_settings()
    embedder = OllamaEmbeddings(model=settings.embedding_model, base_url=settings.ollama_url)
    repos = [entry["name"] for entry in load_repo_list()]
    with queries.connect(settings) as driver:
        client = QdrantClient(url=settings.qdrant_url)
        build_server(driver, client, embedder.embed_query, repos).run(show_banner=False)


if __name__ == "__main__":
    main()
