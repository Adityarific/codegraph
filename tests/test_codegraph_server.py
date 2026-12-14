"""The CodeGraph MCP server, called in memory through a FastMCP client.

Uses the sample repo (tests/sample_repo.py) in the real Neo4j and Qdrant.
Run with: pytest -m integration
"""

import asyncio

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from src.mcp_servers.codegraph.server import build_server
from tests.sample_repo import fake_embed_one

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def server(services):
    driver, client, collection, repo = services
    return build_server(driver, client, fake_embed_one, [repo], collection=collection), repo


def call(server, tool, **arguments):
    async def run():
        async with Client(server) as client:
            return (await client.call_tool(tool, arguments)).data

    return asyncio.run(run())


def test_offers_exactly_four_read_tools(server):
    async def run():
        async with Client(server[0]) as client:
            return sorted(tool.name for tool in await client.list_tools())

    assert asyncio.run(run()) == ["find_symbol", "get_callers", "impact_analysis",
                                  "semantic_search"]


def test_find_symbol_by_name(server):
    server, repo = server
    assert call(server, "find_symbol", repo=repo, name="store") == [
        {"id": "pkg/cookies.py::store", "kind": "function", "path": "pkg/cookies.py",
         "start_line": 5, "end_line": 6, "in_tests": False}
    ]


def test_find_symbol_matches_method_names_and_classes(server):
    server, repo = server
    assert [s["id"] for s in call(server, "find_symbol", repo=repo, name="save")] == [
        "pkg/cookies.py::Jar.save"  # not save_cookies: the whole last part must match
    ]
    jar = call(server, "find_symbol", repo=repo, name="Jar")
    assert [(s["id"], s["kind"]) for s in jar] == [("pkg/cookies.py::Jar", "class")]


def test_find_symbol_with_unknown_name_is_empty(server):
    server, repo = server
    assert call(server, "find_symbol", repo=repo, name="nothing_here") == []


def test_get_callers_gives_file_and_line_of_each_call(server):
    server, repo = server
    assert call(server, "get_callers", repo=repo,
                function_id="pkg/cookies.py::save_cookies") == [
        {"function_id": "pkg/session.py::send", "path": "pkg/session.py", "line": 6},
        {"function_id": "tests/test_cookies.py::test_save_cookies",
         "path": "tests/test_cookies.py", "line": 5},
    ]


def test_impact_analysis_follows_calls_up_to_three_steps(server):
    server, repo = server
    impact = call(server, "impact_analysis", repo=repo, function_id="pkg/cookies.py::store")
    assert impact["function_id"] == "pkg/cookies.py::store"
    assert [(c["function_id"], c["distance"]) for c in impact["callers"]] == [
        ("pkg/cookies.py::save_cookies", 1),
        ("pkg/session.py::send", 2),
        ("pkg/api.py::get", 3),
    ]
    assert [(t["function_id"], t["distance"]) for t in impact["tests"]] == [
        ("tests/test_cookies.py::test_save_cookies", 2),
    ]
    assert impact["callers"][0]["path"] == "pkg/cookies.py"
    assert impact["callers"][0]["start_line"] == 2


def test_impact_analysis_depth_can_be_smaller(server):
    server, repo = server
    impact = call(server, "impact_analysis", repo=repo, function_id="pkg/cookies.py::store",
                  depth=1)
    assert [c["function_id"] for c in impact["callers"]] == ["pkg/cookies.py::save_cookies"]
    assert impact["tests"] == []


def test_semantic_search_returns_citable_hits(server):
    server, repo = server
    hits = call(server, "semantic_search", repo=repo, question="cookies from a response",
                limit=1)
    assert hits[0]["function_id"] == "pkg/cookies.py::save_cookies"
    assert hits[0]["via"] == "vector"
    assert (hits[0]["path"], hits[0]["start_line"], hits[0]["end_line"]) == (
        "pkg/cookies.py", 2, 3)
    assert {h["function_id"] for h in hits} >= {"pkg/session.py::send", "pkg/cookies.py::store"}


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("find_symbol", {"name": "store"}),
        ("get_callers", {"function_id": "pkg/cookies.py::store"}),
        ("impact_analysis", {"function_id": "pkg/cookies.py::store"}),
        ("semantic_search", {"question": "cookies"}),
    ],
)
def test_every_tool_refuses_an_unknown_repository(server, tool, arguments):
    server, _ = server
    with pytest.raises(ToolError, match="unknown repository"):
        call(server, tool, repo="someone/else", **arguments)


@pytest.mark.parametrize(
    "tool, arguments, message",
    [
        ("get_callers", {"function_id": "pkg/nope.py::x"}, "no such function"),
        ("impact_analysis", {"function_id": "pkg/nope.py::x"}, "no such function"),
        ("impact_analysis", {"function_id": "pkg/cookies.py::store", "depth": 9}, "depth"),
        ("find_symbol", {"name": "  "}, "empty"),
        ("semantic_search", {"question": ""}, "empty"),
        ("semantic_search", {"question": "x" * 1001}, "too long"),
        ("semantic_search", {"question": "cookies", "limit": 50}, "limit"),
    ],
)
def test_bad_input_is_refused(server, tool, arguments, message):
    server, repo = server
    with pytest.raises(ToolError, match=message):
        call(server, tool, repo=repo, **arguments)
