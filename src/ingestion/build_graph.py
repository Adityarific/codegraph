"""Turn a parsed repository into graph nodes and edges, following docs/schema.md.

Plain dicts in plain lists, no database: easy to test and to inspect. Loading them into
Neo4j is done by load_neo4j.py.
"""

from dataclasses import dataclass, field

from src.ingestion.commits import CommitInfo
from src.ingestion.parse_repo import FileInfo, RepoInfo, is_test_code
from src.ingestion.resolve import RepoIndex, absolute_module, function_id, is_package, module_name


@dataclass
class Graph:
    files: list[dict] = field(default_factory=list)
    classes: list[dict] = field(default_factory=list)
    functions: list[dict] = field(default_factory=list)
    contains: list[dict] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)
    imports: list[dict] = field(default_factory=list)
    tests: list[dict] = field(default_factory=list)
    total_calls: int = 0  # every call found by the parser
    resolved_calls: int = 0  # calls matched to a function in the repository
    commit_count: int = 0  # filled in when history is loaded
    modified_in_count: int = 0


def last_definitions(file: FileInfo) -> list:
    """One function per name: when a name is defined again in the same file (typing
    overloads, or `if`/`else` versions), the last definition wins, as in Python."""
    by_name = {fn.name: fn for fn in file.functions}
    return [fn for fn in file.functions if by_name[fn.name] is fn]


def _parent(index: RepoIndex, file: FileInfo, function_name: str) -> str:
    """The class a function belongs to (longest matching class name), else its file."""
    parts = function_name.split(".")
    for end in range(len(parts) - 1, 0, -1):
        prefix = ".".join(parts[:end])
        if prefix in index.classes[file.path]:
            return function_id(file.path, prefix)
    return file.path


def _import_target(index: RepoIndex, file: FileInfo, imp) -> str | None:
    """The repository file an import points to, or None if it is outside the repo."""
    module = absolute_module(module_name(file.path), is_package(file.path), imp.module)
    if imp.name and f"{module}.{imp.name}" in index.modules:
        return index.modules[f"{module}.{imp.name}"].path
    if module in index.modules:
        return index.modules[module].path
    return None


def _add_file(graph: Graph, index: RepoIndex, file: FileInfo) -> None:
    external = set()
    seen = set()
    for imp in file.imports:
        target = _import_target(index, file, imp)
        if target is None:
            if not imp.module.startswith("."):
                external.add(imp.module.split(".")[0])
        elif (target, imp.line) not in seen:
            seen.add((target, imp.line))
            graph.imports.append({"from": file.path, "to": target, "line": imp.line})
    graph.files.append({"id": file.path, "path": file.path, "external_imports": sorted(external)})


def _add_classes(graph: Graph, file: FileInfo) -> None:
    for cls in file.classes:
        class_id = function_id(file.path, cls.name)
        graph.classes.append(
            {"id": class_id, "name": cls.name, "path": file.path,
             "start_line": cls.start_line, "end_line": cls.end_line}
        )
        graph.contains.append({"from": file.path, "to": class_id})


def _add_functions(graph: Graph, index: RepoIndex, file: FileInfo) -> None:
    tests = set(file.test_names)
    for fn in last_definitions(file):
        fn_id = function_id(file.path, fn.name)
        graph.functions.append(
            {"id": fn_id, "name": fn.name, "path": file.path, "start_line": fn.start_line,
             "end_line": fn.end_line, "is_test": fn.name in tests,
             "in_tests": is_test_code(file.path)}
        )
        graph.contains.append({"from": _parent(index, file, fn.name), "to": fn_id})


def _add_calls(graph: Graph, index: RepoIndex, file: FileInfo, test_ids: set[str]) -> None:
    seen = set()
    for fn in last_definitions(file):
        caller = function_id(file.path, fn.name)
        for call in fn.calls:
            graph.total_calls += 1
            callee = index.resolve_call(file.path, fn.name, call.name)
            if callee is None:
                continue
            graph.resolved_calls += 1
            if (caller, callee, call.line) not in seen:
                seen.add((caller, callee, call.line))
                graph.calls.append({"from": caller, "to": callee, "line": call.line})


def _add_tests_edges(graph: Graph, test_ids: set[str]) -> None:
    """A test TESTS each non-test function it calls directly."""
    pairs = {(c["from"], c["to"]) for c in graph.calls}
    for caller, callee in sorted(pairs):
        if caller in test_ids and callee not in test_ids:
            graph.tests.append({"from": caller, "to": callee})


def build_graph(repo: RepoInfo) -> Graph:
    index = RepoIndex(repo)
    graph = Graph()
    for file in repo.files:
        _add_file(graph, index, file)
        _add_classes(graph, file)
        _add_functions(graph, index, file)
    test_ids = {f["id"] for f in graph.functions if f["is_test"]}
    for file in repo.files:
        _add_calls(graph, index, file, test_ids)
    _add_tests_edges(graph, test_ids)
    return graph


def commit_rows(commits: list[CommitInfo], known_paths: set[str]) -> tuple[list, list]:
    """Commit nodes and File -[:MODIFIED_IN]-> Commit edges, only for files in the graph.

    `commits` must be newest first. Renames are followed back in time: once we pass the
    commit that renamed old.py to new.py, older commits that touch old.py count for the
    file now called new.py. Commits that touch no file in the graph are left out.
    """
    current_name = {path: path for path in known_paths}  # path then -> path now
    nodes, edges = [], []
    for commit in commits:
        touched = [current_name[p] for p in commit.files if p in current_name]
        touched = list(dict.fromkeys(touched))  # no repeats, order kept
        if touched:
            nodes.append(
                {"sha": commit.sha, "author": commit.author, "date": commit.date,
                 "message": commit.message}
            )
            edges += [{"from": path, "to": commit.sha} for path in touched]
        for old, new in commit.renames:  # before this commit, the file had its old name
            if new in current_name:
                current_name[old] = current_name.pop(new)
    return nodes, edges
