"""Matching call names to real functions. Unmatched calls must give None, never a guess."""

from textwrap import dedent

import pytest

from src.ingestion.parse_repo import parse_repo
from src.ingestion.resolve import RepoIndex, absolute_module, module_name

FILES = {
    "src/pkg/__init__.py": """
        from .core import helper
        """,
    "src/pkg/util.py": """
        def fmt(s):
            return s

        class Thing:
            def method():
                pass
        """,
    "src/pkg/core.py": """
        import os
        import pkg.util as u
        from . import util
        from .util import fmt, Thing

        def helper():
            return fmt("x")

        class Store:
            def save(self):
                self.write()
                helper()

            def write(self):
                os.sync()

            @classmethod
            def make(cls):
                return cls.build()

            @classmethod
            def build(cls):
                return Store.write(None)

        def outer():
            def inner():
                pass
            inner()
            util.fmt("a")
            u.fmt("b")
            Thing.method()
            Thing()
            unknown()
            obj.save()
            self.save()
        """,
    "tests/test_core.py": """
        import pkg
        import pkg.core
        from pkg import helper as h

        def test_helper():
            h()
            pkg.core.helper()
            pkg.helper()
        """,
}


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    root = tmp_path_factory.mktemp("repo")
    for path, text in FILES.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(dedent(text))
    return RepoIndex(parse_repo(root))


def resolve(index, path, caller, call):
    return index.resolve_call(path, caller, call)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/pkg/core.py", "pkg.core"),
        ("src/pkg/__init__.py", "pkg"),
        ("pkg/core.py", "pkg.core"),
        ("tests/test_core.py", "tests.test_core"),
        ("setup.py", "setup"),
    ],
)
def test_module_name(path, expected):
    assert module_name(path) == expected


@pytest.mark.parametrize(
    ("current", "is_package", "module", "expected"),
    [
        ("pkg.core", False, ".util", "pkg.util"),
        ("pkg.core", False, ".", "pkg"),
        ("pkg", True, ".core", "pkg.core"),
        ("pkg.sub.a", False, "..x", "pkg.x"),
        ("pkg.core", False, "os.path", "os.path"),
    ],
)
def test_absolute_module(current, is_package, module, expected):
    assert absolute_module(current, is_package, module) == expected


CORE = "src/pkg/core.py"
UTIL = "src/pkg/util.py"


@pytest.mark.parametrize(
    ("caller", "call", "expected"),
    [
        ("helper", "fmt", f"{UTIL}::fmt"),  # from .util import fmt
        ("Store.save", "self.write", f"{CORE}::Store.write"),  # method on self
        ("Store.save", "helper", f"{CORE}::helper"),  # same file
        ("Store.make", "cls.build", f"{CORE}::Store.build"),  # method on cls
        ("Store.build", "Store.write", f"{CORE}::Store.write"),  # Class.method, same file
        ("outer", "inner", f"{CORE}::outer.inner"),  # nested function
        ("outer", "util.fmt", f"{UTIL}::fmt"),  # from . import util
        ("outer", "u.fmt", f"{UTIL}::fmt"),  # import pkg.util as u
        ("outer", "Thing.method", f"{UTIL}::Thing.method"),  # imported class
    ],
)
def test_resolves_known_calls(index, caller, call, expected):
    assert resolve(index, CORE, caller, call) == expected


@pytest.mark.parametrize(
    ("caller", "call"),
    [
        ("Store.write", "os.sync"),  # outside the repository
        ("outer", "Thing"),  # a class, not a function
        ("outer", "unknown"),  # not defined anywhere
        ("outer", "obj.save"),  # object type unknown
        ("outer", "self.save"),  # `self` outside a class
    ],
)
def test_unmatched_calls_give_none(index, caller, call):
    assert resolve(index, CORE, caller, call) is None


@pytest.mark.parametrize(
    "call",
    ["h", "pkg.core.helper", "pkg.helper"],  # alias, full module path, re-export
)
def test_resolves_calls_from_tests(index, call):
    assert resolve(index, "tests/test_core.py", "test_helper", call) == f"{CORE}::helper"
