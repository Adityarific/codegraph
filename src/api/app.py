"""FastAPI backend for the CodeGraph agent.

Usage: python -m src.api.app      (serves on http://127.0.0.1:8000; needs Neo4j, Qdrant, Ollama)

Endpoints:
- GET  /health  -> {"status": "ok"}
- GET  /repos   -> the repositories the agent may answer about
- POST /ask     {"repo", "question"} -> answer, checked citations, warning, tool steps

The repository is checked before the agent runs. If the agent fails, the reply says so
without details; the details go to the server log, masked for secrets.
"""

import logging
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, HTTPException
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, Field

from src.masking import mask_secrets

MAX_QUESTION = 1000  # characters
MAX_RESULT = 2000  # characters of each tool result shown in the reply
log = logging.getLogger("codegraph.api")

Ask = Callable[[str, str], Awaitable[dict]]


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    repo: str
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


class ToolStep(BaseModel):
    tool: str
    args: dict
    result: str
    error: bool


class AskResponse(BaseModel):
    repo: str
    question: str
    route: str
    answer: str
    citations: list[str]
    bad_citations: list[str]
    warning: str
    tool_rounds: int
    tool_steps: list[ToolStep]


def _cut(text: str) -> str:
    return text if len(text) <= MAX_RESULT else text[:MAX_RESULT] + " ... (cut)"


def tool_steps(messages: list[AnyMessage]) -> list[dict]:
    """Each tool call the agent made, with its result, in order."""
    results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    steps = []
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        for call in message.tool_calls:
            result = results.get(call["id"])
            steps.append({
                "tool": call["name"], "args": call["args"],
                "result": _cut(str(result.content)) if result else "",
                "error": bool(result and result.status == "error"),
            })
    return steps


def create_app(ask: Ask, repos: list[str]) -> FastAPI:
    """`ask(question, repo)` runs the agent and returns its final state."""
    app = FastAPI(title="CodeGraph")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/repos")
    def list_repos() -> list[str]:
        return repos

    @app.post("/ask")
    async def ask_question(request: AskRequest) -> AskResponse:
        if request.repo not in repos:
            raise HTTPException(400, f"unknown repository {request.repo!r}")
        try:
            state = await ask(request.question, request.repo)
        except Exception as error:
            log.error("agent failed: %s", mask_secrets(repr(error)))
            raise HTTPException(500, "the agent failed; see the server log") from None
        return AskResponse(
            repo=request.repo, question=request.question, route=state.get("route", ""),
            answer=state.get("answer", ""), citations=state.get("citations", []),
            bad_citations=state.get("bad_citations", []), warning=state.get("warning", ""),
            tool_rounds=state.get("steps", 0),
            tool_steps=tool_steps(state.get("messages", [])),
        )

    return app


def main() -> None:
    import uvicorn

    from src.agent.graph import ask
    from src.ingestion.clone import load_repo_list

    logging.basicConfig(level=logging.INFO)
    repos = [entry["name"] for entry in load_repo_list()]
    uvicorn.run(create_app(ask, repos), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
