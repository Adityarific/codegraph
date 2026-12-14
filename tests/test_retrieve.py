"""The three retrievers on a small repo loaded into the real Neo4j and Qdrant.

Uses the sample repo in tests/sample_repo.py (the `services` fixture in conftest.py).
Run with: pytest -m integration (the escape test runs without services).
"""

import uuid

import pytest

from src.mcp_servers.codegraph.retrieve import (
    Hit,
    hybrid_search,
    keyword_search,
    lucene_escape,
    vector_search,
)
from tests.sample_repo import fake_embed_one


def test_lucene_escape_makes_special_characters_plain():
    assert lucene_escape('a+b (c) "d" e:f') == 'a\\+b \\(c\\) \\"d\\" e\\:f'
    assert lucene_escape("x && y || !z") == "x \\&\\& y \\|\\| \\!z"


@pytest.mark.integration
def test_keyword_search_finds_words_in_summaries(services):
    driver, _, _, repo = services
    hits = keyword_search(driver, repo, "cookies jar")
    assert hits[0].function_id == "pkg/cookies.py::save_cookies"
    assert hits[0].via == "keyword"
    assert all("tests/" not in hit.path for hit in hits)  # tests left out by default
    assert isinstance(hits[0], Hit)
    assert hits[0].start_line == 2


@pytest.mark.integration
def test_keyword_search_can_include_tests(services):
    driver, _, _, repo = services
    ids = [hit.function_id for hit in keyword_search(driver, repo, "cookies", include_tests=True)]
    assert "tests/test_cookies.py::test_save_cookies" in ids


@pytest.mark.integration
def test_keyword_search_finds_exact_names(services):
    driver, _, _, repo = services
    assert keyword_search(driver, repo, "store")[0].function_id == "pkg/cookies.py::store"


@pytest.mark.integration
def test_keyword_search_survives_special_characters(services):
    driver, _, _, repo = services
    keyword_search(driver, repo, 'save_cookies( [x] AND "jar OR ~ *')  # must not raise


@pytest.mark.integration
def test_keyword_search_in_another_repo_finds_nothing(services):
    driver, _, _, _ = services
    assert keyword_search(driver, f"test/{uuid.uuid4().hex}", "cookies") == []


@pytest.mark.integration
def test_vector_search_finds_by_meaning(services):
    _, client, collection, repo = services
    hits = vector_search(client, fake_embed_one, repo, "cookies from a response",
                         collection=collection)
    assert hits[0].function_id == "pkg/cookies.py::save_cookies"
    assert hits[0].via == "vector"
    assert all("tests/" not in hit.path for hit in hits)


@pytest.mark.integration
def test_hybrid_adds_callers_callees_and_tests(services):
    driver, client, collection, repo = services
    hits = hybrid_search(driver, client, fake_embed_one, repo, "cookies from a response",
                         limit=1, collection=collection)
    found = {hit.function_id: hit.via for hit in hits}
    assert hits[0].function_id == "pkg/cookies.py::save_cookies"
    assert found == {
        "pkg/cookies.py::save_cookies": "vector",
        "pkg/session.py::send": "calls pkg/cookies.py::save_cookies",
        "pkg/cookies.py::store": "called by pkg/cookies.py::save_cookies",
        "tests/test_cookies.py::test_save_cookies": "tests pkg/cookies.py::save_cookies",
    }
