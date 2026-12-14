"""Turning a parsed repository into graph nodes and edges (no database needed)."""

from textwrap import dedent

import pytest

from src.ingestion.build_graph import build_graph
from src.ingestion.parse_repo import parse_repo

FILES = {
    "pkg/__init__.py": "",
    "pkg/store.py": """
        import os
        import requests
        from pkg import util

        class Store:
            def save(self):
                util.fmt("a")
                util.fmt("a")
                self.check()

            def check(self):
                def inner():
                    pass
                inner()
        """,
    "pkg/util.py": """
        def fmt(s):
            return s
        """,
    "tests/test_store.py": """
        from pkg.store import Store
        from pkg.util import fmt

        def helper():
            return fmt(fmt("x"))

        def test_save():
            Store.save(None)
            helper()
            test_other()

        def test_other():
            print(len([]))
        """,
}

STORE = "pkg/store.py"
UTIL = "pkg/util.py"
TEST = "tests/test_store.py"


@pytest.fixture(scope="module")
def graph(tmp_path_factory):
    root = tmp_path_factory.mktemp("repo")
    for path, text in FILES.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(dedent(text))
    return build_graph(parse_repo(root))


def test_file_nodes_with_external_imports(graph):
    files = {f["id"]: f for f in graph.files}
    assert set(files) == {"pkg/__init__.py", STORE, UTIL, TEST}
    assert files[STORE]["external_imports"] == ["os", "requests"]
    assert files[TEST]["external_imports"] == []


def test_class_and_function_nodes(graph):
    assert [c["id"] for c in graph.classes] == [f"{STORE}::Store"]
    functions = {f["id"]: f for f in graph.functions}
    save = functions[f"{STORE}::Store.save"]
    assert (save["name"], save["path"], save["start_line"]) == ("Store.save", STORE, 7)
    assert functions[f"{TEST}::test_save"]["is_test"] is True
    assert functions[f"{TEST}::helper"]["is_test"] is False


def test_contains_edges(graph):
    contains = {(e["from"], e["to"]) for e in graph.contains}
    assert (STORE, f"{STORE}::Store") in contains
    assert (f"{STORE}::Store", f"{STORE}::Store.save") in contains
    assert (f"{STORE}::Store", f"{STORE}::Store.check.inner") in contains
    assert (UTIL, f"{UTIL}::fmt") in contains


def test_call_edges_are_resolved_and_deduplicated(graph):
    calls = sorted((e["from"], e["to"], e["line"]) for e in graph.calls)
    assert calls == [
        (f"{STORE}::Store.check", f"{STORE}::Store.check.inner", 15),
        (f"{STORE}::Store.save", f"{STORE}::Store.check", 10),
        (f"{STORE}::Store.save", f"{UTIL}::fmt", 8),
        (f"{STORE}::Store.save", f"{UTIL}::fmt", 9),
        (f"{TEST}::helper", f"{UTIL}::fmt", 6),
        (f"{TEST}::test_save", f"{STORE}::Store.save", 9),
        (f"{TEST}::test_save", f"{TEST}::helper", 10),
        (f"{TEST}::test_save", f"{TEST}::test_other", 11),
    ]


def test_import_edges_only_inside_the_repository(graph):
    imports = sorted((e["from"], e["to"], e["line"]) for e in graph.imports)
    assert imports == [
        (STORE, UTIL, 4),
        (TEST, STORE, 2),
        (TEST, UTIL, 3),
    ]


def test_tests_edges_point_to_directly_called_non_tests(graph):
    tests = sorted((e["from"], e["to"]) for e in graph.tests)
    assert tests == [
        (f"{TEST}::test_save", f"{STORE}::Store.save"),
        (f"{TEST}::test_save", f"{TEST}::helper"),
    ]


def test_counts_resolved_calls(graph):
    # 11 calls in total; print and len are not in the repo; fmt(fmt(..)) is one edge
    assert graph.total_calls == 11
    assert graph.resolved_calls == 9
    assert len(graph.calls) == 8


def test_redefined_function_keeps_the_last_definition(tmp_path):
    (tmp_path / "mod.py").write_text(
        dedent(
            """
            import typing as t

            def helper():
                pass

            class A:
                @t.overload
                def run(self, x: int) -> int: ...
                @t.overload
                def run(self, x: str) -> str: ...
                def run(self, x):
                    return helper()
            """
        )
    )
    graph = build_graph(parse_repo(tmp_path))
    runs = [f for f in graph.functions if f["name"] == "A.run"]
    assert [(f["start_line"], f["end_line"]) for f in runs] == [(12, 13)]
    assert [(e["from"], e["to"]) for e in graph.calls] == [("mod.py::A.run", "mod.py::helper")]
    assert len([e for e in graph.contains if e["to"] == "mod.py::A.run"]) == 1
