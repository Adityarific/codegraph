from textwrap import dedent

import pytest

from src.ingestion.parse_python import main, parse_file, parse_module, parse_source


def parse(code: str):
    return parse_source(dedent(code))


def by_name(functions):
    return {function.name: function for function in functions}


def call_names(function):
    return [call.name for call in function.calls]


def test_lists_function_with_its_calls():
    functions = parse(
        """
        def greet(name):
            text = format_name(name)
            print(text)
        """
    )
    assert [function.name for function in functions] == ["greet"]
    assert call_names(functions[0]) == ["format_name", "print"]


def test_records_function_and_call_lines():
    functions = parse(
        """
        def greet(name):
            text = format_name(name)
            print(text)
        """
    )
    greet = functions[0]
    assert (greet.start_line, greet.end_line) == (2, 4)
    assert [call.line for call in greet.calls] == [3, 4]


def test_function_without_calls_has_empty_list():
    functions = parse(
        """
        def add(a, b):
            return a + b
        """
    )
    assert functions[0].calls == []


def test_methods_are_named_with_their_class():
    functions = parse(
        """
        class Store:
            def save(self):
                self.write()
        """
    )
    assert call_names(by_name(functions)["Store.save"]) == ["self.write"]


def test_attribute_calls_keep_full_dotted_name():
    functions = parse(
        """
        import os

        def build(a, b):
            return os.path.join(a, b)
        """
    )
    assert call_names(functions[0]) == ["os.path.join"]


def test_nested_function_calls_belong_to_inner_function():
    functions = by_name(
        parse(
            """
            def outer():
                setup()

                def inner():
                    work()

                return inner()
            """
        )
    )
    assert call_names(functions["outer"]) == ["setup", "inner"]
    assert call_names(functions["outer.inner"]) == ["work"]


def test_async_functions_are_included():
    functions = parse(
        """
        async def fetch(url):
            return await get(url)
        """
    )
    assert functions[0].name == "fetch"
    assert call_names(functions[0]) == ["get"]


def test_decorator_and_default_calls_are_not_inside_the_function():
    functions = parse(
        """
        @route("/home")
        def home(limit=default_limit()):
            render()
        """
    )
    assert call_names(functions[0]) == ["render"]
    assert functions[0].start_line == 3


def test_module_level_calls_are_ignored():
    functions = parse(
        """
        setup()

        def run():
            go()
        """
    )
    assert [function.name for function in functions] == ["run"]
    assert call_names(functions[0]) == ["go"]


def test_calls_without_a_plain_name_are_skipped():
    functions = parse(
        """
        def run():
            make_handler()()
        """
    )
    assert call_names(functions[0]) == ["make_handler"]


def test_functions_come_back_in_source_order():
    functions = parse(
        """
        def first():
            pass

        class Thing:
            def second(self):
                pass

        def third():
            pass
        """
    )
    assert [function.name for function in functions] == ["first", "Thing.second", "third"]


def test_syntax_error_is_raised():
    with pytest.raises(SyntaxError):
        parse_source("def broken(:\n    pass\n")


def test_parse_file_reads_from_disk(tmp_path):
    path = tmp_path / "sample.py"
    path.write_text("def hello():\n    print('hi')\n")
    functions = parse_file(path)
    assert functions[0].name == "hello"
    assert call_names(functions[0]) == ["print"]


def test_main_prints_functions_and_calls(tmp_path, capsys):
    path = tmp_path / "sample.py"
    path.write_text("def hello():\n    print('hi')\n")
    main([str(path)])
    output = capsys.readouterr().out
    assert "hello (lines 1-2)" in output
    assert "print (line 2)" in output


# --- classes and imports (parse_module) ---


def module(code: str):
    return parse_module(dedent(code))


def test_parse_module_keeps_functions():
    result = module(
        """
        def run():
            go()
        """
    )
    assert [function.name for function in result.functions] == ["run"]


def test_classes_with_lines_and_nested_names():
    result = module(
        """
        class Outer:
            class Inner:
                pass

            def method(self):
                pass
        """
    )
    assert [(c.name, c.start_line, c.end_line) for c in result.classes] == [
        ("Outer", 2, 7),
        ("Outer.Inner", 3, 4),
    ]


def test_plain_imports():
    result = module(
        """
        import os
        import os.path as p, json
        """
    )
    assert [(i.module, i.name, i.line) for i in result.imports] == [
        ("os", None, 2),
        ("os.path", None, 3),
        ("json", None, 3),
    ]


def test_from_imports_keep_each_name():
    result = module("from collections import OrderedDict, deque\n")
    assert [(i.module, i.name) for i in result.imports] == [
        ("collections", "OrderedDict"),
        ("collections", "deque"),
    ]


def test_relative_imports_keep_their_dots():
    result = module(
        """
        from . import utils
        from ..compat import urlparse
        """
    )
    assert [(i.module, i.name) for i in result.imports] == [
        (".", "utils"),
        ("..compat", "urlparse"),
    ]


def test_imports_inside_functions_are_recorded():
    result = module(
        """
        def load():
            import json
            return json.loads("{}")
        """
    )
    assert [(i.module, i.line) for i in result.imports] == [("json", 3)]


def test_import_aliases_are_kept():
    result = module(
        """
        import numpy as np
        from os import path as p
        import json
        """
    )
    assert [(i.module, i.name, i.alias) for i in result.imports] == [
        ("numpy", None, "np"),
        ("os", "path", "p"),
        ("json", None, None),
    ]
