"""Match call names (as written in the code) to real functions in the same repository.

A call becomes a graph edge only when it matches a function for sure. Anything else
gives None and is skipped, never guessed. Rules, tried in order:

  inner()            a function nested in the caller
  self.m(), cls.m()  a method of the class the caller is in
  f()                a top-level function in the same file, or one imported by name
  Class.m()          a method of a class in the same file, or of an imported class
  mod.f()            a function in a module imported with `import mod` (or an alias)

Imports through a package `__init__.py` (re-exports) are followed a few levels.
Known limits: inherited methods (including `super().m()`), calls on objects in
variables (`obj.save()`), and calls to classes (constructors) are not matched.
"""

from src.ingestion.parse_repo import FileInfo, RepoInfo

MAX_REEXPORT_DEPTH = 3


def module_name(path: str) -> str:
    """'src/pkg/core.py' -> 'pkg.core', 'pkg/__init__.py' -> 'pkg'."""
    parts = path.removesuffix(".py").split("/")
    if parts[0] == "src" and len(parts) > 1:
        parts = parts[1:]
    if parts[-1] == "__init__" and len(parts) > 1:
        parts = parts[:-1]
    return ".".join(parts)


def is_package(path: str) -> bool:
    return path.endswith("__init__.py")


def absolute_module(current: str, current_is_package: bool, module: str) -> str:
    """Turn a relative import ('.util', '..x') into a full module name."""
    level = len(module) - len(module.lstrip("."))
    if level == 0:
        return module
    base = current.split(".")
    if not current_is_package:
        base = base[:-1]  # a module's own package
    base = base[: len(base) - (level - 1)]  # each extra dot goes up one package
    rest = module[level:]
    return ".".join(base + ([rest] if rest else []))


def function_id(path: str, qualified_name: str) -> str:
    return f"{path}::{qualified_name}"


class RepoIndex:
    """Lookup tables over a parsed repository, used to match calls."""

    def __init__(self, repo: RepoInfo) -> None:
        self.files = {file.path: file for file in repo.files}
        self.modules = {module_name(file.path): file for file in repo.files}
        self.functions = {f.path: {fn.name for fn in f.functions} for f in repo.files}
        self.classes = {f.path: {c.name for c in f.classes} for f in repo.files}
        self._scopes: dict[str, dict] = {}

    # --- what names a file can see through its imports ---

    def scope(self, path: str) -> dict[str, tuple]:
        """Local name -> ('module', name) or ('symbol', module, name)."""
        if path not in self._scopes:
            self._scopes[path] = self._build_scope(self.files[path])
        return self._scopes[path]

    def _build_scope(self, file: FileInfo) -> dict[str, tuple]:
        current, package = module_name(file.path), is_package(file.path)
        scope: dict[str, tuple] = {}
        for imp in file.imports:
            module = absolute_module(current, package, imp.module)
            if imp.name is None:  # import a.b  /  import a.b as x
                scope[imp.alias or module] = ("module", module)
            elif f"{module}.{imp.name}" in self.modules:  # from pkg import submodule
                scope[imp.alias or imp.name] = ("module", f"{module}.{imp.name}")
            else:  # from module import name
                scope[imp.alias or imp.name] = ("symbol", module, imp.name)
        return scope

    # --- finding a top-level function or class in a module ---

    def find_function(self, module: str, name: str, depth: int = 0) -> str | None:
        file = self.modules.get(module)
        if file is None:
            return None
        if name in self.functions[file.path]:
            return function_id(file.path, name)
        target = self.scope(file.path).get(name)
        if target and target[0] == "symbol" and depth < MAX_REEXPORT_DEPTH:
            return self.find_function(target[1], target[2], depth + 1)
        return None

    def find_class(self, module: str, name: str, depth: int = 0) -> tuple[str, str] | None:
        file = self.modules.get(module)
        if file is None:
            return None
        if name in self.classes[file.path]:
            return file.path, name
        target = self.scope(file.path).get(name)
        if target and target[0] == "symbol" and depth < MAX_REEXPORT_DEPTH:
            return self.find_class(target[1], target[2], depth + 1)
        return None

    def _method(self, path: str, class_name: str, method: str) -> str | None:
        name = f"{class_name}.{method}"
        return function_id(path, name) if name in self.functions[path] else None

    def _enclosing_class(self, path: str, caller: str) -> str | None:
        parts = caller.split(".")
        for end in range(len(parts) - 1, 0, -1):
            prefix = ".".join(parts[:end])
            if prefix in self.classes[path]:
                return prefix
        return None

    # --- the rules ---

    def resolve_call(self, path: str, caller: str, call: str) -> str | None:
        """Return the id of the function `call` refers to, or None if not sure."""
        parts = call.split(".")
        if len(parts) == 1:
            return self._plain_call(path, caller, call)
        if parts[0] in ("self", "cls") and len(parts) == 2:
            class_name = self._enclosing_class(path, caller)
            return self._method(path, class_name, parts[1]) if class_name else None
        return self._dotted_call(path, parts[:-1], parts[-1])

    def _plain_call(self, path: str, caller: str, name: str) -> str | None:
        functions = self.functions[path]
        if f"{caller}.{name}" in functions:
            return function_id(path, f"{caller}.{name}")
        if name in functions:
            return function_id(path, name)
        target = self.scope(path).get(name)
        if target and target[0] == "symbol":
            return self.find_function(target[1], target[2])
        return None

    def _dotted_call(self, path: str, head: list[str], last: str) -> str | None:
        joined = ".".join(head)
        if joined in self.classes[path]:  # Class.method in the same file
            return self._method(path, joined, last)
        scope = self.scope(path)
        for end in range(len(head), 0, -1):  # longest imported prefix first
            target = scope.get(".".join(head[:end]))
            if target:
                return self._through_import(target, head[end:], last)
        return None

    def _through_import(self, target: tuple, rest: list[str], last: str) -> str | None:
        if target[0] == "module":
            module = ".".join([target[1], *rest])
            if module in self.modules:  # mod.f / pkg.sub.f
                return self.find_function(module, last)
            found = self.find_class(target[1], ".".join(rest))  # mod.Class.m
        else:
            found = self.find_class(target[1], ".".join([target[2], *rest]))  # Class.m
        return self._method(found[0], found[1], last) if found else None
