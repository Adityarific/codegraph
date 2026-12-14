"""List the functions in a Python file and the calls made inside each one.

Uses only the standard library `ast` module. Every function and call keeps its line
number so answers can later cite file and line.

Usage: python -m src.ingestion.parse_python path/to/file.py
"""

import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CallInfo:
    name: str  # as written in the code, e.g. "print", "self.save", "os.path.join"
    line: int


@dataclass
class FunctionInfo:
    name: str  # qualified, e.g. "run", "Store.save", "outer.inner"
    start_line: int  # the line with `def`
    end_line: int
    calls: list[CallInfo] = field(default_factory=list)


@dataclass
class ClassInfo:
    name: str  # qualified, e.g. "Store", "Outer.Inner"
    start_line: int  # the line with `class`
    end_line: int


@dataclass
class ImportInfo:
    module: str  # "os.path", or with leading dots when relative: ".", "..compat"
    name: str | None  # the imported name for `from x import name`, else None
    line: int
    alias: str | None = None  # the `as` name, if any


@dataclass
class ModuleInfo:
    functions: list[FunctionInfo]
    classes: list[ClassInfo]
    imports: list[ImportInfo]


def _dotted_name(node: ast.expr) -> str | None:
    """Turn `a`, `a.b` or `a.b.c` into a string. Anything else gives None."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted_name(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


class _ModuleCollector(ast.NodeVisitor):
    """Walks the tree, keeping track of which class or function we are inside."""

    def __init__(self) -> None:
        self.functions: list[FunctionInfo] = []
        self.classes: list[ClassInfo] = []
        self.imports: list[ImportInfo] = []
        self._scope: list[str] = []  # names of enclosing classes and functions
        self._open: list[FunctionInfo] = []  # enclosing functions, innermost last

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_all(node.decorator_list + node.bases + node.keywords)
        name = ".".join(self._scope + [node.name])
        self.classes.append(ClassInfo(name, node.lineno, node.end_lineno or node.lineno))
        self._scope.append(node.name)
        self._visit_all(node.body)
        self._scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        # Decorators, defaults and annotations run outside the function body.
        self._visit_all(node.decorator_list)
        self.visit(node.args)
        if node.returns:
            self.visit(node.returns)

        name = ".".join(self._scope + [node.name])
        info = FunctionInfo(name, node.lineno, node.end_lineno or node.lineno)
        self.functions.append(info)

        self._scope.append(node.name)
        self._open.append(info)
        self._visit_all(node.body)
        self._open.pop()
        self._scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node: ast.Call) -> None:
        self.generic_visit(node)  # inner calls first, in the order they run
        name = _dotted_name(node.func)
        if self._open and name:
            self._open[-1].calls.append(CallInfo(name, node.lineno))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(ImportInfo(alias.name, None, node.lineno, alias.asname))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = "." * node.level + (node.module or "")
        for alias in node.names:
            self.imports.append(ImportInfo(module, alias.name, node.lineno, alias.asname))

    def _visit_all(self, nodes: list) -> None:
        for node in nodes:
            self.visit(node)


def parse_module(source: str) -> ModuleInfo:
    """Return the functions (with calls), classes and imports in the source, in order."""
    collector = _ModuleCollector()
    collector.visit(ast.parse(source))
    return ModuleInfo(collector.functions, collector.classes, collector.imports)


def parse_source(source: str) -> list[FunctionInfo]:
    """Return every function in the source, in order, with its calls."""
    return parse_module(source).functions


def parse_file(path: str | Path) -> list[FunctionInfo]:
    path = Path(path)
    return parse_source(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        raise SystemExit("usage: python -m src.ingestion.parse_python FILE.py")
    for function in parse_file(args[0]):
        print(f"{function.name} (lines {function.start_line}-{function.end_line})")
        for call in function.calls:
            print(f"    {call.name} (line {call.line})")


if __name__ == "__main__":
    main()
