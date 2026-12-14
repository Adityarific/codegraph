"""Cypher queries on the code graph. The schema is in docs/schema.md.

Values are always passed as Cypher parameters ($repo, $id), never pasted into the
query text, so a strange function name cannot change what the query does.
"""

from dataclasses import dataclass

from neo4j import Driver, GraphDatabase, RoutingControl

from src.config import Settings

GET_CALLERS = """
MATCH (caller:Function)-[c:CALLS]->(f:Function {repo: $repo, id: $id})
RETURN caller.id AS function_id, caller.path AS path, c.line AS line
ORDER BY path, line
"""


@dataclass(frozen=True)
class Caller:
    function_id: str  # e.g. "src/store.py::Store.flush"
    path: str  # file that contains the caller
    line: int  # line of the call, for citations


def connect(settings: Settings) -> Driver:
    """Open a Neo4j driver. Close it when done (or use it in a `with` block)."""
    auth = (settings.neo4j_user, settings.neo4j_password)
    return GraphDatabase.driver(settings.neo4j_uri, auth=auth)


def get_callers(driver: Driver, repo: str, function_id: str) -> list[Caller]:
    """Return every function in `repo` that calls `function_id`, ordered by file and line."""
    records, _, _ = driver.execute_query(
        GET_CALLERS, repo=repo, id=function_id, routing_=RoutingControl.READ
    )
    return [Caller(r["function_id"], r["path"], r["line"]) for r in records]


FUNCTION_EXISTS = """
MATCH (f:Function {repo: $repo, id: $id}) RETURN count(f) > 0 AS found
"""


def function_exists(driver: Driver, repo: str, function_id: str) -> bool:
    records, _, _ = driver.execute_query(
        FUNCTION_EXISTS, repo=repo, id=function_id, routing_=RoutingControl.READ
    )
    return records[0]["found"]


FIND_SYMBOL = """
CALL () {
    MATCH (n:Function {repo: $repo}) RETURN n, 'function' AS kind
    UNION
    MATCH (n:Class {repo: $repo}) RETURN n, 'class' AS kind
}
WITH n, kind WHERE n.name = $name OR n.name ENDS WITH '.' + $name
RETURN n.id AS id, kind, n.path AS path, n.start_line AS start_line, n.end_line AS end_line
ORDER BY path, start_line
LIMIT $limit
"""


def find_symbol(driver: Driver, repo: str, name: str, limit: int = 20) -> list[dict]:
    """Functions and classes named `name`; `send` also matches `Session.send`."""
    records, _, _ = driver.execute_query(
        FIND_SYMBOL, repo=repo, name=name, limit=limit, routing_=RoutingControl.READ
    )
    return [record.data() for record in records]


# The depth cannot be a Cypher parameter inside *1..n, so there is one query per depth.
IMPACT = """
MATCH (f:Function {{repo: $repo, id: $id}})
MATCH path = (caller:Function)-[:CALLS*1..{depth}]->(f)
WHERE caller <> f
WITH caller, min(length(path)) AS distance
RETURN caller.id AS function_id, caller.path AS path, caller.start_line AS start_line,
       caller.in_tests AS in_tests, distance
ORDER BY distance, path, start_line
"""
MAX_DEPTH = 3


def impact(driver: Driver, repo: str, function_id: str, depth: int = MAX_DEPTH) -> list[dict]:
    """Every function that reaches `function_id` in 1..depth calls, nearest first."""
    if not 1 <= depth <= MAX_DEPTH:
        raise ValueError(f"depth must be 1 to {MAX_DEPTH}")
    records, _, _ = driver.execute_query(
        IMPACT.format(depth=depth), repo=repo, id=function_id, routing_=RoutingControl.READ
    )
    return [record.data() for record in records]
