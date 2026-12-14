"""The read_file MCP tool, called in memory through a FastMCP client."""

import asyncio

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from src.mcp_servers.files_demo.server import MAX_BYTES, build_server


@pytest.fixture
def root(tmp_path):
    project = tmp_path / "project"
    (project / "pkg").mkdir(parents=True)
    (project / "app.py").write_text("import os\nprint('hi')\n")
    (project / "pkg" / "util.py").write_text("def add(a, b):\n    return a + b\n")
    (tmp_path / "secret.txt").write_text("outside the root")
    return project


def call(root, path):
    async def run():
        async with Client(build_server(root)) as client:
            result = await client.call_tool("read_file", {"path": path})
            return result.data

    return asyncio.run(run())


def refused(root, path):
    with pytest.raises(ToolError) as error:
        call(root, path)
    return str(error.value)


def test_server_offers_only_read_file(root):
    async def run():
        async with Client(build_server(root)) as client:
            return [tool.name for tool in await client.list_tools()]

    assert asyncio.run(run()) == ["read_file"]


def test_reads_file_with_line_numbers(root):
    assert call(root, "app.py") == "1: import os\n2: print('hi')"


def test_reads_file_in_subfolder(root):
    assert call(root, "pkg/util.py").startswith("1: def add(a, b):")


def test_refuses_parent_folder_escape(root):
    assert "outside" in refused(root, "../secret.txt")


def test_refuses_absolute_path(root):
    assert "relative" in refused(root, str(root / "app.py"))


def test_refuses_symlink_pointing_outside(root):
    (root / "link.txt").symlink_to(root.parent / "secret.txt")
    assert "outside" in refused(root, "link.txt")


def test_refuses_missing_file(root):
    assert "no such file" in refused(root, "missing.py")


def test_refuses_folder(root):
    assert "no such file" in refused(root, "pkg")


def test_refuses_large_file(root):
    (root / "big.py").write_text("x" * (MAX_BYTES + 1))
    assert "too large" in refused(root, "big.py")


def test_refuses_binary_file(root):
    (root / "image.bin").write_bytes(b"\xff\xfe\x00\x81")
    assert "not a text file" in refused(root, "image.bin")
