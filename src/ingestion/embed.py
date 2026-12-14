"""Embed every function (its name, summary and code) into Qdrant with nomic-embed-text.

Usage: python -m src.ingestion.embed     (after load_neo4j and summarize)

One point per function, in the collection COLLECTION. The point id comes from the repo
and the function id, so a rerun replaces points instead of adding copies. The payload
keeps the repo, id, path, name, start and end line, summary, whether it is a test
and whether it is test code (`in_tests`),
so a search hit can be cited by file and line. Code is masked for secrets first.

nomic-embed-text expects "search_document: " before stored text and "search_query: "
before a question.
"""

import uuid
from collections.abc import Callable
from pathlib import Path

from neo4j import Driver
from qdrant_client import QdrantClient, models

from src.masking import mask_secrets

COLLECTION = "functions"
VECTOR_SIZE = 768  # nomic-embed-text
MAX_CODE_LINES = 60  # enough to show what a function does; the model trims longer text
BATCH_SIZE = 64
DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "
ID_NAMESPACE = uuid.UUID("6f1c4f5e-2b7a-4c1e-9a43-0c0de6a9a9a1")  # fixed, any value works

Embed = Callable[[list[str]], list[list[float]]]

READ_FUNCTIONS = """
MATCH (f:Function {repo: $repo})
RETURN f.id AS id, f.path AS path, f.name AS name, f.start_line AS start_line,
       f.end_line AS end_line, f.summary AS summary, f:Test AS is_test,
       f.in_tests AS in_tests
ORDER BY f.id
"""


def read_functions(driver: Driver, repo: str) -> list[dict]:
    records, _, _ = driver.execute_query(READ_FUNCTIONS, repo=repo)
    return [record.data() for record in records]


def point_id(repo: str, function_id: str) -> str:
    return str(uuid.uuid5(ID_NAMESPACE, f"{repo}|{function_id}"))


def chunk_text(row: dict, file_lines: list[str]) -> str:
    """The text that is embedded for one function."""
    code = "\n".join(file_lines[row["start_line"] - 1 : row["end_line"]][:MAX_CODE_LINES])
    parts = [f"{row['path']} {row['name']}", row["summary"] or "", mask_secrets(code)]
    return DOCUMENT_PREFIX + "\n\n".join(part for part in parts if part)


def ensure_collection(client: QdrantClient, collection: str = COLLECTION) -> None:
    if client.collection_exists(collection):
        return
    vectors = models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE)
    client.create_collection(collection, vectors_config=vectors)
    client.create_payload_index(collection, "repo", models.PayloadSchemaType.KEYWORD)


def repo_filter(repo: str) -> models.Filter:
    match = models.FieldCondition(key="repo", match=models.MatchValue(value=repo))
    return models.Filter(must=[match])


def embed_rows(
    client: QdrantClient, collection: str, repo: str, root: str | Path, rows: list[dict],
    embed: Embed,
) -> int:
    """Replace this repo's points with one point per row. Returns the number stored."""
    client.delete(collection, points_selector=models.FilterSelector(filter=repo_filter(repo)))
    files: dict[str, list[str]] = {}
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        for row in batch:
            if row["path"] not in files:
                text = (Path(root) / row["path"]).read_text(encoding="utf-8")
                files[row["path"]] = text.splitlines()
        vectors = embed([chunk_text(row, files[row["path"]]) for row in batch])
        points = [
            models.PointStruct(id=point_id(repo, row["id"]), vector=vector,
                               payload={"repo": repo, **row})
            for row, vector in zip(batch, vectors, strict=True)
        ]
        client.upsert(collection, points=points)
    return len(rows)


def main() -> None:
    from langchain_ollama import OllamaEmbeddings

    from src.config import load_settings
    from src.ingestion.clone import clone_path, load_repo_list
    from src.mcp_servers.codegraph.queries import connect

    settings = load_settings()
    embedder = OllamaEmbeddings(model=settings.embedding_model, base_url=settings.ollama_url)
    client = QdrantClient(url=settings.qdrant_url)
    ensure_collection(client)
    with connect(settings) as driver:
        for entry in load_repo_list():
            name = entry["name"]
            rows = read_functions(driver, name)
            stored = embed_rows(client, COLLECTION, name, clone_path(name), rows,
                                embedder.embed_documents)
            print(f"{name}: {stored} functions embedded", flush=True)


if __name__ == "__main__":
    main()
