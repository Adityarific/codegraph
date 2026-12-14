"""Three ways to find the functions that answer a question. Phase 6 compares them.

- keyword_search: words in function names and summaries (Neo4j full-text index)
- vector_search: closest meaning (Qdrant, nomic-embed-text vectors)
- hybrid_search: vector hits, then their callers, callees and tests from the graph

Every hit has the file and the start and end line, so answers can cite them. Test code
(see parse_repo.is_test_code) is left out of keyword and vector results unless asked
for; hybrid search adds the tests of the functions it finds.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from neo4j import Driver, RoutingControl
from qdrant_client import QdrantClient, models

from src.ingestion.embed import COLLECTION, QUERY_PREFIX, repo_filter

MAX_NEIGHBOURS = 5  # graph neighbours added per vector hit in hybrid search
EmbedQuery = Callable[[str], list[float]]


@dataclass(frozen=True)
class Hit:
    function_id: str
    path: str
    name: str
    start_line: int
    end_line: int
    summary: str | None
    score: float
    via: str  # "keyword", "vector", or how it is linked, e.g. "calls <function id>"


def _hit(node: dict, score: float, via: str) -> Hit:
    return Hit(node["id"], node["path"], node["name"], node["start_line"], node["end_line"],
               node.get("summary"), score, via)


LUCENE_SPECIAL = re.compile(r'([+\-&|!(){}\[\]^"~*?:\\/])')


def lucene_escape(text: str) -> str:
    """Make every character plain text, so a question cannot use the query syntax."""
    return LUCENE_SPECIAL.sub(r"\\\1", text)


KEYWORD_SEARCH = """
CALL db.index.fulltext.queryNodes('function_text', $text) YIELD node, score
WHERE node.repo = $repo AND ($include_tests OR NOT node.in_tests)
RETURN node {.id, .path, .name, .start_line, .end_line, .summary} AS node, score
ORDER BY score DESC, node.id
LIMIT $limit
"""


def keyword_search(
    driver: Driver, repo: str, text: str, limit: int = 5, include_tests: bool = False
) -> list[Hit]:
    if not text.strip():
        return []
    records, _, _ = driver.execute_query(
        KEYWORD_SEARCH, text=lucene_escape(text), repo=repo, limit=limit,
        include_tests=include_tests, routing_=RoutingControl.READ,
    )
    return [_hit(r["node"], r["score"], "keyword") for r in records]


def vector_search(
    client: QdrantClient, embed_query: EmbedQuery, repo: str, text: str, limit: int = 5,
    include_tests: bool = False, collection: str = COLLECTION,
) -> list[Hit]:
    query_filter = repo_filter(repo)
    if not include_tests:
        no_tests = models.FieldCondition(key="in_tests", match=models.MatchValue(value=False))
        query_filter.must.append(no_tests)
    points = client.query_points(
        collection, query=embed_query(QUERY_PREFIX + text), limit=limit,
        query_filter=query_filter,
    ).points
    return [_hit(point.payload, point.score, "vector") for point in points]


NEIGHBOURS = """
UNWIND $ids AS seed_id
MATCH (seed:Function {repo: $repo, id: seed_id})
CALL (seed) {
    MATCH (n:Function)-[:CALLS]->(seed) WHERE NOT n.in_tests
    RETURN n, 'calls' AS link, 1 AS rank
    UNION
    MATCH (seed)-[:CALLS]->(n:Function) RETURN n, 'called by' AS link, 2 AS rank
    UNION
    MATCH (n:Test) WHERE (n)-[:TESTS]->(seed) OR (n)-[:CALLS]->(seed)
    RETURN n, 'tests' AS link, 3 AS rank
}
WITH seed_id, n, link, rank ORDER BY rank, n.path, n.start_line
WITH seed_id, collect({node: n {.id, .path, .name, .start_line, .end_line, .summary},
                       link: link})[..$max] AS found
RETURN seed_id, found
"""


def graph_neighbours(driver: Driver, repo: str, ids: list[str]) -> dict[str, list[dict]]:
    """For each function id: up to MAX_NEIGHBOURS callers, callees and tests."""
    records, _, _ = driver.execute_query(
        NEIGHBOURS, repo=repo, ids=ids, max=MAX_NEIGHBOURS, routing_=RoutingControl.READ
    )
    return {r["seed_id"]: r["found"] for r in records}


def hybrid_search(
    driver: Driver, client: QdrantClient, embed_query: EmbedQuery, repo: str, text: str,
    limit: int = 5, collection: str = COLLECTION,
) -> list[Hit]:
    """Vector hits first, then each hit's graph neighbours (no repeats)."""
    seeds = vector_search(client, embed_query, repo, text, limit, collection=collection)
    neighbours = graph_neighbours(driver, repo, [hit.function_id for hit in seeds])
    hits = {hit.function_id: hit for hit in seeds}
    for seed in seeds:
        for item in neighbours.get(seed.function_id, []):
            node = item["node"]
            if node["id"] not in hits:
                via = f"{item['link']} {seed.function_id}"
                hits[node["id"]] = _hit(node, seed.score, via)
    return list(hits.values())
