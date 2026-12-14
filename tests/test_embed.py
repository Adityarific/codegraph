"""Embedding functions into Qdrant. Unit tests need nothing; the rest use the real Qdrant
with a fake embedder (and one real call to nomic-embed-text through Ollama)."""

import uuid

import pytest

from src.ingestion.embed import (
    MAX_CODE_LINES,
    VECTOR_SIZE,
    chunk_text,
    embed_rows,
    ensure_collection,
    point_id,
)
from src.masking import MASK

ROW = {
    "id": "pkg/a.py::Box.open",
    "path": "pkg/a.py",
    "name": "Box.open",
    "start_line": 2,
    "end_line": 3,
    "summary": "Opens the box.",
    "is_test": False,
    "in_tests": False,
}
LINES = ["class Box:", "    def open(self):", "        return 1"]


def test_chunk_has_path_name_summary_and_code():
    text = chunk_text(ROW, LINES)
    assert text.startswith("search_document: ")
    assert "pkg/a.py" in text
    assert "Box.open" in text
    assert "Opens the box." in text
    assert "def open(self):\n        return 1" in text
    assert "class Box" not in text  # only the function's own lines


def test_chunk_without_summary():
    text = chunk_text({**ROW, "summary": None}, LINES)
    assert "None" not in text
    assert "def open(self):" in text


def test_chunk_masks_secrets():
    lines = ["def connect():", '    password = "hunter2-very-secret"']
    text = chunk_text({**ROW, "start_line": 1, "end_line": 2}, lines)
    assert "hunter2-very-secret" not in text
    assert MASK in text


def test_chunk_cuts_long_code():
    lines = [f"    x{i} = {i}" for i in range(200)]
    text = chunk_text({**ROW, "start_line": 1, "end_line": 200}, lines)
    assert f"x{MAX_CODE_LINES - 1} =" in text
    assert f"x{MAX_CODE_LINES} =" not in text


def test_point_id_is_stable_and_differs_by_repo():
    assert point_id("a/b", "x.py::f") == point_id("a/b", "x.py::f")
    assert point_id("a/b", "x.py::f") != point_id("c/d", "x.py::f")
    uuid.UUID(point_id("a/b", "x.py::f"))  # a valid UUID string


def fake_embed(texts):
    """Same text gives the same vector; 'open' texts point one way, others another."""
    return [[1.0, 0.0] + [0.0] * (VECTOR_SIZE - 2) if "open" in t
            else [0.0, 1.0] + [0.0] * (VECTOR_SIZE - 2) for t in texts]


@pytest.fixture
def qdrant():
    from qdrant_client import QdrantClient

    from src.config import MissingSettingError, load_settings

    try:
        settings = load_settings()
    except MissingSettingError as error:
        pytest.skip(str(error))
    client = QdrantClient(url=settings.qdrant_url, timeout=10)
    try:
        client.get_collections()
    except Exception:
        pytest.skip("Qdrant is not running: docker compose up -d")
    collection = f"test_{uuid.uuid4().hex}"
    ensure_collection(client, collection)
    yield client, collection
    client.delete_collection(collection)


def count(client, collection, repo):
    from qdrant_client import models

    match = models.FieldCondition(key="repo", match=models.MatchValue(value=repo))
    return client.count(collection, count_filter=models.Filter(must=[match])).count


@pytest.mark.integration
def test_rows_are_stored_with_payload_and_replaced_on_rerun(qdrant, tmp_path):
    client, collection = qdrant
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("\n".join(LINES) + "\n")
    other = {**ROW, "id": "pkg/a.py::Box", "name": "Box", "start_line": 1, "end_line": 1,
             "summary": "A box."}

    assert embed_rows(client, collection, "x/one", tmp_path, [ROW, other], fake_embed) == 2
    embed_rows(client, collection, "x/two", tmp_path, [ROW], fake_embed)
    embed_rows(client, collection, "x/one", tmp_path, [ROW], fake_embed)  # rerun, one row left

    assert count(client, collection, "x/one") == 1
    assert count(client, collection, "x/two") == 1
    point = client.retrieve(collection, [point_id("x/one", ROW["id"])])[0]
    assert point.payload == {"repo": "x/one", **ROW}


@pytest.mark.integration
def test_search_finds_the_closest_function(qdrant, tmp_path):
    from qdrant_client import models

    client, collection = qdrant
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("\n".join(LINES) + "\n")
    other = {**ROW, "id": "pkg/a.py::Box", "name": "Box", "start_line": 1, "end_line": 1,
             "summary": "A box."}
    embed_rows(client, collection, "x/one", tmp_path, [ROW, other], fake_embed)
    match = models.FieldCondition(key="repo", match=models.MatchValue(value="x/one"))
    hits = client.query_points(
        collection, query=fake_embed(["open"])[0], limit=1,
        query_filter=models.Filter(must=[match]),
    ).points
    assert hits[0].payload["id"] == "pkg/a.py::Box.open"


@pytest.mark.integration
def test_real_embedding_model_gives_768_numbers():
    from langchain_ollama import OllamaEmbeddings

    embedder = OllamaEmbeddings(model="nomic-embed-text", base_url="http://localhost:11434")
    try:
        vectors = embedder.embed_documents(["search_document: def add(a, b): return a + b"])
    except Exception:
        pytest.skip("Ollama is not running or nomic-embed-text is not pulled")
    assert len(vectors[0]) == VECTOR_SIZE
