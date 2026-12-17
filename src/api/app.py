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
- GET  /code    ?repo&path&start&end -> the cited lines with context, and a GitHub link
- GET  /graph   ?repo&cite=path.py:12 ... -> the cited functions with callers, callees, tests
- GET  /status  -> are Neo4j, Qdrant and Ollama up; what each repository's graph holds
- GET  /audit   ?limit -> the newest audit log entries (approvals, refusals, writes)
- GET  /results -> the Phase 6 benchmark results per setup

The repository is checked before the agent runs. If the agent fails, the reply says so
without details; the details go to the server log, masked for secrets.
"""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, Field

from src.masking import mask_logging, mask_secrets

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
    test_output: str = ""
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
    seconds: float = 0.0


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
        test_output=mask_secrets((state.get("test_result") or {}).get("output_tail", "")),
        attempt=state.get("attempt", 0), error=state.get("error", ""),
    )


def create_app(ask: Ask, repos: list[str], fixer=None, fix_repo: str = "",
               target_repo: str = "", info=None) -> FastAPI:
    """`ask(question, repo)` runs the agent and returns its final state. `fixer` is the
    fixer graph (src/agent/fixer.py); without it the /fix endpoints answer 404. `info`
    gives the read-only views (src/api/info.py); without it those answer 404."""
    app = FastAPI(title="CodeGraph")

    def need_info() -> None:
        if info is None:
            raise HTTPException(404, "the read-only views are not set up")

    def need_repo(repo: str) -> None:
        if repo not in repos:
            raise HTTPException(400, f"unknown repository {repo!r}")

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
        started = time.monotonic()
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
            seconds=round(time.monotonic() - started, 1),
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

    @app.get("/code")
    def code(repo: str, path: str, start: int = Query(ge=1), end: int = Query(ge=1)) -> dict:
        need_info()
        need_repo(repo)
        try:
            return info.code(repo, path, start, max(start, end))
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @app.get("/graph")
    def graph(repo: str, cite: Annotated[list[str] | None, Query(max_length=30)] = None) -> dict:
        need_info()
        need_repo(repo)
        return info.graph(repo, cite or [])

    @app.get("/status")
    def status() -> dict:
        need_info()
        return info.status()

    @app.get("/audit")
    def audit(limit: int = Query(default=50, ge=1, le=500)) -> list[dict]:
        need_info()
        return info.audit(limit)

    @app.get("/results")
    def results() -> dict:
        need_info()
        return info.results()

    return app


def main() -> None:
    import asyncio

    import uvicorn
    from qdrant_client import QdrantClient

    from src.agent.fixer import build_live_fixer, fixer_ready
    from src.agent.graph import ask
    from src.api.info import LiveInfo
    from src.config import load_settings
    from src.ingestion.clone import load_repo_list
    from src.mcp_servers.codegraph.queries import connect

    logging.basicConfig(level=logging.INFO)
    mask_logging()  # every log line is masked for secrets
    repos = [entry["name"] for entry in load_repo_list()]
    settings = load_settings()
    fixer, fix_repo = None, ""
    if fixer_ready(settings):
        fixer, fix_repo = asyncio.run(build_live_fixer(settings))
    else:
        log.info("fixer off: set GITHUB_WRITE_TOKEN, TARGET_REPO and APPROVAL_SECRET")
    with connect(settings) as driver:
        info = LiveInfo(driver, QdrantClient(url=settings.qdrant_url), settings,
                        load_repo_list())
        app = create_app(ask, repos, fixer=fixer, fix_repo=fix_repo,
                         target_repo=settings.target_repo, info=info)
        uvicorn.run(app, host=settings.api_host, port=8000)


if __name__ == "__main__":
    main()
