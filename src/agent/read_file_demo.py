"""Toy LangGraph graph with one step that calls the read_file MCP tool.

    START -> read_file -> END

The step starts src/mcp_servers/files_demo/server.py as a separate process and talks to
it over MCP (stdio) through langchain-mcp-adapters, the same way the real agent will
reach its tool servers. No language model yet: the tool call is fixed.
"""

import asyncio
import sys
from pathlib import Path
from typing import TypedDict

from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class State(TypedDict, total=False):
    root: str  # folder the server may read from
    path: str  # file to read, relative to root
    content: str  # numbered file text, empty if refused
    error: str  # refusal message, empty on success


def server_config(root: str) -> dict:
    """How to start the MCP server. Only the root folder is passed, no secrets.

    With no `env` given, the MCP stdio client hands the server only HOME, LOGNAME,
    PATH, SHELL and USER, so keys from .env never reach it.
    """
    return {
        "files": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "src.mcp_servers.files_demo.server", "--root", root],
            "cwd": str(PROJECT_ROOT),
        }
    }


def text_of(content) -> str:
    """Tool results arrive as a list of content blocks; join their text."""
    if isinstance(content, str):
        return content
    return "".join(block.get("text", "") for block in content)


async def read_file(state: State) -> State:
    client = MultiServerMCPClient(server_config(state["root"]))
    tool = {t.name: t for t in await client.get_tools()}["read_file"]
    call = {"name": "read_file", "args": {"path": state["path"]}, "id": "1", "type": "tool_call"}
    message = await tool.ainvoke(call)
    if message.status == "error":
        return {"content": "", "error": text_of(message.content)}
    return {"content": text_of(message.content), "error": ""}


def build_graph() -> CompiledStateGraph:
    graph = StateGraph(State)
    graph.add_node("read_file", read_file)
    graph.add_edge(START, "read_file")
    graph.add_edge("read_file", END)
    return graph.compile()


def read_through_mcp(root: str | Path, path: str) -> State:
    """Run the graph once and return its final state."""
    return asyncio.run(build_graph().ainvoke({"root": str(root), "path": path}))
