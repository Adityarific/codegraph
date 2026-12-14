"""Load parsed repositories into Neo4j, following docs/schema.md.

Usage: python -m src.ingestion.load_neo4j   (loads every repo in eval/repos.toml,
                                              cloned under data/repos/)

Loading a repository first deletes its old graph, then creates everything again,
so running it twice never makes duplicates. Rows are sent in batches with UNWIND.
"""

from pathlib import Path

from neo4j import Driver

from src.config import load_settings
from src.ingestion.build_graph import Graph, build_graph
from src.ingestion.clone import clone_path, load_repo_list
from src.ingestion.parse_repo import parse_repo
from src.mcp_servers.codegraph.queries import connect

CONSTRAINTS = [
    "CREATE CONSTRAINT file_id IF NOT EXISTS FOR (n:File) REQUIRE (n.repo, n.id) IS UNIQUE",
    "CREATE CONSTRAINT class_id IF NOT EXISTS FOR (n:Class) REQUIRE (n.repo, n.id) IS UNIQUE",
    "CREATE CONSTRAINT function_id IF NOT EXISTS FOR (n:Function) REQUIRE (n.repo, n.id) IS UNIQUE",
]

CREATE_FILES = """
UNWIND $rows AS row
CREATE (:File {repo: $repo, id: row.id, path: row.path, external_imports: row.external_imports})
"""
CREATE_CLASSES = """
UNWIND $rows AS row
CREATE (:Class {repo: $repo, id: row.id, name: row.name, path: row.path,
                start_line: row.start_line, end_line: row.end_line})
"""
CREATE_FUNCTIONS = """
UNWIND $rows AS row
CREATE (:Function {repo: $repo, id: row.id, name: row.name, path: row.path,
                   start_line: row.start_line, end_line: row.end_line})
"""
MARK_TESTS = """
UNWIND $rows AS row
MATCH (f:Function {repo: $repo, id: row.id})
SET f:Test
"""
FILE_CONTAINS = """
UNWIND $rows AS row
MATCH (a:File {repo: $repo, id: row.from})
MATCH (b {repo: $repo, id: row.to}) WHERE b:Class OR b:Function
CREATE (a)-[:CONTAINS]->(b)
"""
CLASS_CONTAINS = """
UNWIND $rows AS row
MATCH (a:Class {repo: $repo, id: row.from}), (b:Function {repo: $repo, id: row.to})
CREATE (a)-[:CONTAINS]->(b)
"""
CREATE_CALLS = """
UNWIND $rows AS row
MATCH (a:Function {repo: $repo, id: row.from}), (b:Function {repo: $repo, id: row.to})
CREATE (a)-[:CALLS {line: row.line}]->(b)
"""
CREATE_IMPORTS = """
UNWIND $rows AS row
MATCH (a:File {repo: $repo, id: row.from}), (b:File {repo: $repo, id: row.to})
CREATE (a)-[:IMPORTS {line: row.line}]->(b)
"""
CREATE_TESTS = """
UNWIND $rows AS row
MATCH (a:Test {repo: $repo, id: row.from}), (b:Function {repo: $repo, id: row.to})
CREATE (a)-[:TESTS]->(b)
"""

BATCH_SIZE = 1000


def create_constraints(driver: Driver) -> None:
    for constraint in CONSTRAINTS:
        driver.execute_query(constraint)


def delete_repo(driver: Driver, repo: str) -> None:
    driver.execute_query("MATCH (n {repo: $repo}) DETACH DELETE n", repo=repo)


def _write(driver: Driver, query: str, repo: str, rows: list[dict]) -> None:
    for start in range(0, len(rows), BATCH_SIZE):
        driver.execute_query(query, repo=repo, rows=rows[start : start + BATCH_SIZE])


def write_graph(driver: Driver, repo: str, graph: Graph) -> None:
    from_file = [e for e in graph.contains if "::" not in e["from"]]
    from_class = [e for e in graph.contains if "::" in e["from"]]
    tests = [f for f in graph.functions if f["is_test"]]
    steps = [
        (CREATE_FILES, graph.files),
        (CREATE_CLASSES, graph.classes),
        (CREATE_FUNCTIONS, graph.functions),
        (MARK_TESTS, tests),
        (FILE_CONTAINS, from_file),
        (CLASS_CONTAINS, from_class),
        (CREATE_CALLS, graph.calls),
        (CREATE_IMPORTS, graph.imports),
        (CREATE_TESTS, graph.tests),
    ]
    for query, rows in steps:
        _write(driver, query, repo, rows)


def load_repo(driver: Driver, repo: str, root: str | Path) -> Graph:
    """Parse the folder, build the graph, and replace this repo's graph in Neo4j."""
    graph = build_graph(parse_repo(root))
    create_constraints(driver)
    delete_repo(driver, repo)
    write_graph(driver, repo, graph)
    return graph


def main() -> None:
    with connect(load_settings()) as driver:
        for entry in load_repo_list():
            graph = load_repo(driver, entry["name"], clone_path(entry["name"]))
            share = graph.resolved_calls / graph.total_calls if graph.total_calls else 0
            print(
                f"{entry['name']}: {len(graph.files)} files, {len(graph.functions)} functions, "
                f"{len(graph.calls)} CALLS, {len(graph.imports)} IMPORTS, "
                f"{len(graph.tests)} TESTS; calls matched {graph.resolved_calls}/"
                f"{graph.total_calls} ({share:.0%})"
            )


if __name__ == "__main__":
    main()
