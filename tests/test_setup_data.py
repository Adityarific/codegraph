"""First-run setup: summaries come from the seed, and a loaded system is not reloaded."""

import json

from src.setup_data import copy_seed, is_ready, seed_model


def write_seed(folder, model="gemma4:e2b"):
    folder.mkdir(parents=True)
    entry = {"src/a.py": {"hash": "h", "model": model, "summaries": {"f": "Does f."}}}
    (folder / "me__repo.json").write_text(json.dumps(entry))


def test_copy_seed_fills_only_missing_files(tmp_path):
    seed, cache = tmp_path / "seed", tmp_path / "cache"
    write_seed(seed)
    cache.mkdir()
    (cache / "other.json").write_text("{}")
    assert copy_seed(seed, cache) == ["me__repo.json"]
    assert (cache / "me__repo.json").exists()
    (cache / "me__repo.json").write_text("{}")  # a newer local cache is kept
    assert copy_seed(seed, cache) == []
    assert (cache / "me__repo.json").read_text() == "{}"


def test_seed_model_is_read_from_the_seed(tmp_path):
    write_seed(tmp_path / "seed", model="some-model:1b")
    assert seed_model(tmp_path / "seed") == "some-model:1b"


def test_ready_needs_functions_and_one_vector_each():
    assert is_ready(functions=991, vectors=991)
    assert not is_ready(functions=991, vectors=10)
    assert not is_ready(functions=0, vectors=0)
