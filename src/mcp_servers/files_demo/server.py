"""Toy MCP server with one tool, read_file, limited to one root folder.

Usage: python -m src.mcp_servers.files_demo.server --root DIR

The tool returns the file with line numbers so answers can cite lines. It refuses
anything outside the root (absolute paths, `..`, symlinks that lead out), missing
files, folders, large files and binary files. Refusals are raised as ToolError, so
the caller sees them as errors and not as file content.
"""

import argparse
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

MAX_BYTES = 100_000


def resolve_inside(root: Path, path: str) -> Path:
    """Turn a relative path into a real file path inside root, or refuse."""
    if Path(path).is_absolute():
        raise ToolError("refused: path must be relative to the project root")
    real_root = root.resolve()
    target = (real_root / path).resolve()  # follows `..` and symlinks
    if not target.is_relative_to(real_root):
        raise ToolError("refused: path is outside the project root")
    if not target.is_file():
        raise ToolError(f"refused: no such file: {path}")
    return target


def number_lines(text: str) -> str:
    return "\n".join(f"{n}: {line}" for n, line in enumerate(text.splitlines(), start=1))


def read_text(target: Path) -> str:
    if target.stat().st_size > MAX_BYTES:
        raise ToolError(f"refused: file is too large (over {MAX_BYTES} bytes)")
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ToolError("refused: not a text file") from error


def build_server(root: str | Path) -> FastMCP:
    root = Path(root)
    server = FastMCP("files-demo")

    @server.tool
    def read_file(path: str) -> str:
        """Read a text file from the project, with line numbers. `path` is relative."""
        return number_lines(read_text(resolve_inside(root, path)))

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Toy MCP server with read_file.")
    parser.add_argument("--root", required=True, help="folder the tool may read from")
    args = parser.parse_args()
    build_server(args.root).run(show_banner=False)  # stdio transport


if __name__ == "__main__":
    main()
