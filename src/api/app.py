"""FastAPI backend for the CodeGraph agent.

Usage: python -m src.api.app      (serves on http://127.0.0.1:8000; needs Neo4j, Qdrant, Ollama)

Endpoints:
- GET  /health  -> {"status": "ok"}
- GET  /repos   -> the repositories the agent may answer about
- POST /ask     {"repo", "question"} -> answer, checked citations, warning, tool steps
- GET  /fix     -> the repository the fixer reads and the fork it writes to
- POST /fix     {"task"} -> the approval card, and a thread_id to reply to
- POST /fix/{thread_id}/reply {"approved", "approved_by"} -> the next card, or the end:
                pr_opened (with the draft pull request), rejected, tests_failed, no_fix

The repository is checked before the agent runs. If the agent fails, the reply says so
without details; the details go to the server log, masked for secrets.
"""

import logging
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, HTTPException
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, Field

from src.masking import mask_secrets

MAX_QUESTION = 1000  # characters
MAX_TASK = 2000  # characters
MAX_RESULT = 2000  # characters of each tool result shown in the reply
log = logging.getLogger("codegraph.api")

Ask = Callable[[str, str], Awaitable[dict]]


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    repo: str
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


class FixRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    task: str = Field(min_length=1, max_length=MAX_TASK)


class FixReplyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, strict=True)
    approved: bool
    approved_by: str = Field(min_length=1, max_length=60)


class FixResponse(BaseModel):
    thread_id: str
    status: str  # waiting_for_approval, pr_opened, rejected, tests_failed, no_fix, ...
    card: dict | None = None
    pr: dict | None = None
    test_summary: str = ""
    attempt: int = 0
    error: str = ""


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


def fix_response(thread_id: str, state: dict) -> FixResponse:
    paused = state.get("__interrupt__")
    return FixResponse(
        thread_id=thread_id,
        status="waiting_for_approval" if paused else state.get("outcome", "unknown"),
        card=paused[0].value if paused else None, pr=state.get("pr"),
        test_summary=(state.get("test_result") or {}).get("summary", ""),
        attempt=state.get("attempt", 0), error=state.get("error", ""),
    )


def create_app(ask: Ask, repos: list[str], fixer=None, fix_repo: str = "",
               target_repo: str = "") -> FastAPI:
    """`ask(question, repo)` runs the agent and returns its final state. `fixer` is the
    fixer graph (src/agent/fixer.py); without it the /fix endpoints answer 404."""
    app = FastAPI(title="CodeGraph")

    def need_fixer() -> None:
        if fixer is None:
            raise HTTPException(404, "the fixer is not set up (TARGET_REPO, write token)")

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

    @app.get("/fix")
    def fix_info() -> dict:
        need_fixer()
        return {"repo": fix_repo, "target_repo": target_repo}

    @app.post("/fix")
    async def start_fix(request: FixRequest) -> FixResponse:
        need_fixer()
        thread_id = uuid.uuid4().hex
        config = {"configurable": {"thread_id": thread_id}}
        try:
            state = await fixer.ainvoke({"repo": fix_repo, "task": request.task}, config)
        except Exception as error:
            log.error("fixer failed: %s", mask_secrets(repr(error)))
            raise HTTPException(500, "the fixer failed; see the server log") from None
        return fix_response(thread_id, state)

    @app.post("/fix/{thread_id}/reply")
    async def reply_fix(thread_id: str, request: FixReplyRequest) -> FixResponse:
        from src.agent.fixer import resume

        need_fixer()
        snapshot = fixer.get_state({"configurable": {"thread_id": thread_id}})
        if not snapshot.values:
            raise HTTPException(404, "no such fix run")
        if not snapshot.next:
            raise HTTPException(409, "this fix run is not waiting for approval")
        try:
            state = await resume(fixer, thread_id, request.model_dump())
        except Exception as error:
            log.error("fixer failed: %s", mask_secrets(repr(error)))
            raise HTTPException(500, "the fixer failed; see the server log") from None
        return fix_response(thread_id, state)

    return app


def main() -> None:
    import asyncio

    import uvicorn

    from src.agent.fixer import build_live_fixer, fixer_ready
    from src.agent.graph import ask
    from src.config import load_settings
    from src.ingestion.clone import load_repo_list

    logging.basicConfig(level=logging.INFO)
    repos = [entry["name"] for entry in load_repo_list()]
    settings = load_settings()
    fixer, fix_repo = None, ""
    if fixer_ready(settings):
        fixer, fix_repo = asyncio.run(build_live_fixer(settings))
    else:
        log.info("fixer off: set GITHUB_WRITE_TOKEN, TARGET_REPO and APPROVAL_SECRET")
    app = create_app(ask, repos, fixer=fixer, fix_repo=fix_repo,
                     target_repo=settings.target_repo)
    uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
