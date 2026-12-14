"""Check that Neo4j and Qdrant answer. Run with: pytest -m integration"""

import pytest

from src.config import MissingSettingError, load_settings

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def settings():
    try:
        return load_settings()
    except MissingSettingError as error:
        pytest.skip(str(error))


def test_neo4j_answers(settings):
    from neo4j import GraphDatabase
    from neo4j.exceptions import ServiceUnavailable

    auth = (settings.neo4j_user, settings.neo4j_password)
    try:
        with GraphDatabase.driver(settings.neo4j_uri, auth=auth) as driver:
            records, _, _ = driver.execute_query("RETURN 1 AS ok")
    except ServiceUnavailable:
        pytest.skip("Neo4j is not running: docker compose up -d")
    assert records[0]["ok"] == 1


def test_qdrant_answers(settings):
    from qdrant_client import QdrantClient

    client = QdrantClient(url=settings.qdrant_url, timeout=3)
    try:
        collections = client.get_collections()
    except Exception:
        pytest.skip("Qdrant is not running: docker compose up -d")
    assert collections is not None
