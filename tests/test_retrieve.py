"""The three retrievers on a small repo loaded into the real Neo4j and Qdrant.

A fake embedder (word counts) stands in for nomic-embed-text, so results are predictable.
Run with: pytest -m integration (the escape test runs without services).
"""

import math
import re
import uuid
import zlib
from textwrap import dedent

import pytest

from src.ingestion.embed import VECTOR_SIZE, embed_rows, ensure_collection, read_functions
from src.ingestion.load_neo4j import delete_repo, load_repo
from src.ingestion.summarize import write_summaries
from src.mcp_servers.codegraph.retrieve import (
    Hit,
    hybrid_search,
    keyword_search,
    lucene_escape,
    vector_search,
)

FILES = {
    "pkg/__init__.py": "",
    "pkg/cookies.py": """
        def save_cookies(jar, response):
            return store(jar, response.headers)

        def store(jar, headers):
            jar.update(headers)
        """,
    "pkg/session.py": """
        from pkg.cookies import save_cookies

        def send(request):
            response = request()
            save_cookies({}, response)
            return response
        """,
    "tests/helpers.py": """
        def fake_cookies():
            return {}
        """,
    "tests/test_cookies.py": """
        from pkg.cookies import save_cookies

        def test_save_cookies():
            save_cookies({}, None)
        """,
}
SUMMARIES = {
    "pkg/cookies.py::save_cookies": "Saves cookies from a response into the jar.",
    "pkg/cookies.py::store": "Updates the jar with header values.",
    "pkg/session.py::send": "Sends a request and returns the response.",
    "tests/test_cookies.py::test_save_cookies": "Checks that cookies are saved.",
    "tests/helpers.py::fake_cookies": "Builds fake cookies from a response jar.",
}


def fake_embed_one(text: str) -> list[float]:
    """Count words into 768 buckets, then scale to length 1."""
    vector = [0.0] * VECTOR_SIZE
    for word in re.findall(r"[a-z]+", text.lower().removeprefix("search_query: ")):
        vector[zlib.crc32(word.encode()) % VECTOR_SIZE] += 1.0
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


def fake_embed(texts):
    return [fake_embed_one(t) for t in texts]


def test_lucene_escape_makes_special_characters_plain():
    assert lucene_escape('a+b (c) "d" e:f') == 'a\\+b \\(c\\) \\"d\\" e\\:f'
    assert lucene_escape("x && y || !z") == "x \\&\\& y \\|\\| \\!z"


@pytest.fixture(scope="module")
def services(tmp_path_factory):
    from qdrant_client import QdrantClient

    from src.config import MissingSettingError, load_settings
    from src.mcp_servers.codegraph.queries import connect

    try:
        settings = load_settings()
    except MissingSettingError as error:
        pytest.skip(str(error))
    driver = connect(settings)
    client = QdrantClient(url=settings.qdrant_url, timeout=10)
    try:
        driver.verify_connectivity()
        client.get_collections()
    except Exception:
        driver.close()
        pytest.skip("Neo4j or Qdrant is not running: docker compose up -d")

    root = tmp_path_factory.mktemp("repo")
    for path, text in FILES.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(dedent(text))
    repo = f"test/{uuid.uuid4().hex}"
    collection = f"test_{uuid.uuid4().hex}"
    load_repo(driver, repo, root)
    write_summaries(driver, repo, SUMMARIES)
    driver.execute_query("CALL db.awaitIndexes(30)")
    ensure_collection(client, collection)
    embed_rows(client, collection, repo, root, read_functions(driver, repo), fake_embed)
    yield driver, client, collection, repo
    client.delete_collection(collection)
    delete_repo(driver, repo)
    driver.close()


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
