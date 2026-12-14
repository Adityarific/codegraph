import pytest


@pytest.fixture
def fake_env():
    """A clean set of settings for tests. Never reads the real .env file."""
    return {
        "NEO4J_URI": "bolt://localhost:7687",
        "NEO4J_USER": "neo4j",
        "NEO4J_PASSWORD": "test-password-123",
        "QDRANT_URL": "http://localhost:6333",
    }


@pytest.fixture(scope="session")
def services(tmp_path_factory):
    """The sample repo (tests/sample_repo.py) loaded into the real Neo4j and Qdrant.

    Yields (driver, qdrant client, collection, repo). Skips when the services are down.
    Everything is written under a random repo and collection name and deleted after.
    """
    import uuid
    from textwrap import dedent

    from qdrant_client import QdrantClient

    from src.config import MissingSettingError, load_settings
    from src.ingestion.embed import embed_rows, ensure_collection, read_functions
    from src.ingestion.load_neo4j import delete_repo, load_repo
    from src.ingestion.summarize import write_summaries
    from src.mcp_servers.codegraph.queries import connect
    from tests.sample_repo import FILES, SUMMARIES, fake_embed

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
