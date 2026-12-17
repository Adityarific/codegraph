"""First-run setup for docker compose: clone, load the graph, summaries, embeddings.

    python -m src.setup_data

Summarizing every function with a local model takes hours on a computer without a GPU,
so the summaries used in the evaluation are kept in seed/summaries/. They are copied to
data/summaries/ (the summary cache) and the summary step runs with the model that made
them, so every function is a cache hit and no summary is asked from the model. To make
new summaries instead, run `python -m src.ingestion.summarize` with SUMMARY_MODEL set.

If the graph and the vectors are already loaded, only the clone step runs.
"""

import json
import os
import shutil
from pathlib import Path

SEED_DIR = Path("seed/summaries")
CACHE_DIR = Path("data/summaries")


def copy_seed(seed: Path = SEED_DIR, cache: Path = CACHE_DIR) -> list[str]:
    """Copy seed files that are not in the cache yet; return their names."""
    cache.mkdir(parents=True, exist_ok=True)
    copied = []
    for file in sorted(seed.glob("*.json")):
        if not (cache / file.name).exists():
            shutil.copy(file, cache / file.name)
            copied.append(file.name)
    return copied


def seed_model(seed: Path = SEED_DIR) -> str:
    """The model that wrote the seed summaries."""
    for file in sorted(seed.glob("*.json")):
        for entry in json.loads(file.read_text()).values():
            return entry["model"]
    raise SystemExit(f"no summaries in {seed}")


def is_ready(functions: int, vectors: int) -> bool:
    return functions > 0 and vectors >= functions


def counts(settings) -> tuple[int, int]:
    from qdrant_client import QdrantClient

    from src.ingestion.embed import COLLECTION
    from src.mcp_servers.codegraph.queries import connect

    with connect(settings) as driver:
        functions = driver.execute_query("MATCH (f:Function) RETURN count(f) AS n").records[0]["n"]
    client = QdrantClient(url=settings.qdrant_url)
    vectors = client.count(COLLECTION).count if client.collection_exists(COLLECTION) else 0
    return functions, vectors


def main() -> None:
    from src.config import load_settings
    from src.ingestion import clone, embed, load_neo4j, summarize

    clone.main()
    functions, vectors = counts(load_settings())
    if is_ready(functions, vectors):
        print(f"already loaded: {functions} functions, {vectors} vectors")
        return
    print("seed summaries copied:", copy_seed() or "none needed")
    load_neo4j.main()
    os.environ["SUMMARY_MODEL"] = seed_model()  # every summary is then a cache hit
    summarize.main()
    embed.main()


if __name__ == "__main__":
    main()
