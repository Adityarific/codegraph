"""A tiny repository for tests of the retrievers and the CodeGraph MCP server.

Calls: api.get -> session.send -> cookies.save_cookies -> cookies.store,
and tests/test_cookies.py::test_save_cookies -> save_cookies.
A fake embedder (word counts) stands in for nomic-embed-text, so results are predictable.
"""

import math
import re
import zlib

from src.ingestion.embed import VECTOR_SIZE

FILES = {
    "pkg/__init__.py": "",
    "pkg/cookies.py": """
        def save_cookies(jar, response):
            return store(jar, response.headers)

        def store(jar, headers):
            jar.update(headers)

        class Jar:
            def save(self):
                pass
        """,
    "pkg/session.py": """
        from pkg.cookies import save_cookies

        def send(request):
            response = request()
            save_cookies({}, response)
            return response
        """,
    "pkg/api.py": """
        from pkg.session import send

        def get(url):
            return send(url)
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
    "pkg/cookies.py::Jar.save": "Does nothing.",
    "pkg/session.py::send": "Sends a request and returns the response.",
    "pkg/api.py::get": "Sends a GET request to a URL.",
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


def fake_embed(texts: list[str]) -> list[list[float]]:
    return [fake_embed_one(t) for t in texts]
