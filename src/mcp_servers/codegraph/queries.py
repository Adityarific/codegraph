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
