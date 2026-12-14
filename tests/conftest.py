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
