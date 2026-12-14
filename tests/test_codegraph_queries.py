"""get_callers against the real Neo4j. Run with: pytest -m integration

Each test writes a tiny graph under its own random repo name and deletes it afterwards,
so nothing else in the database is touched.
"""

import uuid

import pytest

from src.config import MissingSettingError, load_settings
from src.mcp_servers.codegraph.queries import Caller, connect, get_callers

pytestmark = pytest.mark.integration

# store.py: Store.save is called by Store.flush (line 12) and by run (line 30).
# report.py: build is called by nobody. File CONTAINS edges must not count as calls.
SAMPLE_GRAPH = """
CREATE (file:File {repo: $repo, id: 'src/store.py', path: 'src/store.py'})
CREATE (save:Function {repo: $repo, id: 'src/store.py::Store.save', path: 'src/store.py'})
CREATE (flush:Function {repo: $repo, id: 'src/store.py::Store.flush', path: 'src/store.py'})
CREATE (run:Function {repo: $repo, id: 'src/app.py::run', path: 'src/app.py'})
CREATE (build:Function {repo: $repo, id: 'src/report.py::build', path: 'src/report.py'})
CREATE (file)-[:CONTAINS]->(save)
CREATE (flush)-[:CALLS {line: 12}]->(save)
CREATE (run)-[:CALLS {line: 30}]->(save)
"""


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


def _new_repo(driver):
    repo = f"test/{uuid.uuid4().hex}"
    driver.execute_query(SAMPLE_GRAPH, repo=repo)
    return repo


def _delete_repo(driver, repo):
    driver.execute_query("MATCH (n {repo: $repo}) DETACH DELETE n", repo=repo)


@pytest.fixture
def repo(driver):
    name = _new_repo(driver)
    yield name
    _delete_repo(driver, name)


def test_returns_callers_with_file_and_line(driver, repo):
    callers = get_callers(driver, repo, "src/store.py::Store.save")
    assert callers == [
        Caller("src/app.py::run", "src/app.py", 30),
        Caller("src/store.py::Store.flush", "src/store.py", 12),
    ]


def test_function_with_no_callers_returns_empty_list(driver, repo):
    assert get_callers(driver, repo, "src/report.py::build") == []


def test_unknown_function_returns_empty_list(driver, repo):
    assert get_callers(driver, repo, "src/missing.py::nothing") == []


def test_other_repository_is_not_returned(driver, repo):
    other = _new_repo(driver)
    try:
        callers = get_callers(driver, repo, "src/store.py::Store.save")
        assert len(callers) == 2
    finally:
        _delete_repo(driver, other)


def test_contains_edges_are_not_counted_as_calls(driver, repo):
    callers = get_callers(driver, repo, "src/store.py::Store.save")
    assert "src/store.py" not in [caller.function_id for caller in callers]


def test_injection_style_id_is_treated_as_plain_text(driver, repo):
    evil = "x'}) MATCH (n) DETACH DELETE n //"
    assert get_callers(driver, repo, evil) == []
    assert len(get_callers(driver, repo, "src/store.py::Store.save")) == 2
