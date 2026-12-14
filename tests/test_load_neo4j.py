"""Loading a parsed repository into the real Neo4j. Run with: pytest -m integration"""

import uuid
from textwrap import dedent

import pytest

from src.config import MissingSettingError, load_settings
from src.ingestion.load_neo4j import delete_repo, load_repo
from src.mcp_servers.codegraph.queries import Caller, connect, get_callers

pytestmark = pytest.mark.integration

FILES = {
    "pkg/__init__.py": "",
    "pkg/util.py": """
        def fmt(s):
            return s
        """,
    "pkg/store.py": """
        from pkg.util import fmt

        class Store:
            def save(self):
                return fmt("a")
        """,
    "tests/test_store.py": """
        from pkg.store import Store

        def test_save():
            Store.save(None)
        """,
}


@pytest.fixture(scope="module")
def driver():
    try:
        settings = load_settings()
    except MissingSettingError as error:
        pytest.skip(str(error))
    driver = connect(settings)
    try:
        driver.verify_connectivity()
    except Exception:
        driver.close()
        pytest.skip("Neo4j is not running: docker compose up -d")
    yield driver
    driver.close()


@pytest.fixture
def loaded(driver, tmp_path):
    for path, text in FILES.items():
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(dedent(text))
    repo = f"test/{uuid.uuid4().hex}"
    load_repo(driver, repo, tmp_path)
    yield repo, tmp_path
    delete_repo(driver, repo)


def count(driver, query, repo):
    records, _, _ = driver.execute_query(query, repo=repo)
    return records[0]["n"]


def label_counts(driver, repo):
    query = "MATCH (n {repo: $repo}) UNWIND labels(n) AS label RETURN label, count(*) AS n"
    records, _, _ = driver.execute_query(query, repo=repo)
    return {r["label"]: r["n"] for r in records}


def edge_counts(driver, repo):
    query = "MATCH ({repo: $repo})-[r]->() RETURN type(r) AS type, count(*) AS n"
    records, _, _ = driver.execute_query(query, repo=repo)
    return {r["type"]: r["n"] for r in records}


def test_nodes_are_loaded_with_labels(driver, loaded):
    repo, _ = loaded
    assert label_counts(driver, repo) == {"File": 4, "Class": 1, "Function": 3, "Test": 1}


def test_edges_are_loaded(driver, loaded):
    repo, _ = loaded
    assert edge_counts(driver, repo) == {
        "CONTAINS": 4,  # util->fmt, store->Store, Store->save, test file->test_save
        "CALLS": 2,  # save->fmt, test_save->save
        "IMPORTS": 2,  # store->util, test file->store
        "TESTS": 1,  # test_save->save
    }


def test_get_callers_works_on_loaded_graph(driver, loaded):
    repo, _ = loaded
    assert get_callers(driver, repo, "pkg/util.py::fmt") == [
        Caller("pkg/store.py::Store.save", "pkg/store.py", 6)
    ]


def test_reloading_does_not_duplicate(driver, loaded):
    repo, root = loaded
    load_repo(driver, repo, root)
    assert label_counts(driver, repo) == {"File": 4, "Class": 1, "Function": 3, "Test": 1}
    assert sum(edge_counts(driver, repo).values()) == 9


def test_delete_removes_only_that_repo(driver, loaded):
    repo, root = loaded
    other = f"test/{uuid.uuid4().hex}"
    load_repo(driver, other, root)
    delete_repo(driver, other)
    assert count(driver, "MATCH (n {repo: $repo}) RETURN count(n) AS n", other) == 0
    assert count(driver, "MATCH (n {repo: $repo}) RETURN count(n) AS n", repo) == 8  # 4+1+3
