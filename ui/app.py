"""Streamlit screen for CodeGraph.

Pages (sidebar):
- Ask: ask about a repository. Each answer shows its time and tool rounds, every checked
  citation with the real code (cited lines marked) and a GitHub link at the pinned
  commit, the code graph around the cited functions, and every tool step.
- Fix: describe a bug, follow the steps (search, proposal, your approval, sandbox tests,
  draft pull request), read the diff, approve or reject.
- Repositories: are Neo4j, Qdrant and Ollama up; what each repository's graph holds.
- Safety: the audit log: every approval, refusal, test run and write.
- Results: the Phase 6 benchmark: four setups on the same questions.

Usage: streamlit run ui/app.py      (start the backend first: python -m src.api.app)
"""

import json
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `ui` can be imported
from ui import client  # noqa: E402
from ui.parts import ICONS, code_view, fix_progress, graph_dot, split_citation  # noqa: E402

API_URL = os.environ.get("CODEGRAPH_API_URL", "http://127.0.0.1:8000")
MAX_CODE = 8  # citations whose code is fetched for one answer
PAGES = ["Ask", "Fix", "Repositories", "Safety", "Results"]
EXAMPLES = {
    "psf/requests": ["Which functions call extract_cookies_to_jar?",
                     "When does requests change the HTTP method while following a redirect?"],
    "pallets/itsdangerous": ["Where is it checked that a timestamped signature has not expired?",
                             "Which functions call base64_decode?"],
    "theskumar/python-dotenv": ["Which functions call find_dotenv?",
                                "What happens to a line in a .env file that cannot be parsed?"],
}


# --- Ask ------------------------------------------------------------------------------

def fetch_extras(repo: str, reply: dict) -> dict:
    """The code behind each checked citation and the graph around them (once per answer)."""
    code = {}
    for citation in [c for c in reply["citations"] if ".py:" in c][:MAX_CODE]:
        path, start, end = split_citation(citation)
        try:
            code[citation] = client.get_code(API_URL, repo, path, start, end)
        except client.BackendError as error:
            code[citation] = {"error": str(error)}
    try:
        graph = client.get_graph(API_URL, repo, list(code)) if code else None
    except client.BackendError:
        graph = None
    return {"code": code, "graph": graph}


def show_citation(citation: str, found: dict) -> None:
    with st.expander(f"📄 {citation}"):
        if "error" in found:
            st.caption(f"Code not available: {found['error']}")
            return
        _, start, end = split_citation(citation)
        st.code(code_view(found["lines"], start, end), language="python")
        if found.get("url"):
            st.markdown(f"[Open on GitHub at the pinned commit]({found['url']})")


def show_reply(reply: dict, extras: dict) -> None:
    time_taken, rounds, checked = st.columns(3)
    time_taken.metric("Time", f"{reply.get('seconds', 0):.0f} s")
    rounds.metric("Tool rounds", reply["tool_rounds"])
    checked.metric("Checked citations", len(reply["citations"]))
    st.markdown(reply["answer"])
    if reply["citations"]:
        st.caption("Checked citations: " + ", ".join(reply["citations"]))
    for citation, found in extras.get("code", {}).items():
        show_citation(citation, found)
    if reply["bad_citations"]:
        st.error("Cited but not found in the repository: " + ", ".join(reply["bad_citations"]))
    if reply["warning"]:
        st.warning(reply["warning"])
    graph = extras.get("graph")
    if graph and graph["nodes"]:
        with st.expander("🕸️ Code graph around the cited functions"):
            st.caption("Yellow: cited · blue: callers and callees · green: tests")
            st.graphviz_chart(graph_dot(graph))
    for step in reply["tool_steps"]:
        label = f"{'⚠️ ' if step['error'] else ''}Tool: {step['tool']}"
        with st.expander(label):
            st.code(json.dumps(step["args"], indent=1), language="json")
            st.code(step["result"])


def ask_screen() -> None:
    try:
        repos = client.list_repos(API_URL)
    except client.BackendError as error:
        st.error(str(error))
        return
    repo = st.selectbox("Repository", repos)
    history = st.session_state.setdefault("history", [])
    with st.expander("Example questions", expanded=not history):
        for n, example in enumerate(EXAMPLES.get(repo, [])):
            if st.button(example, key=f"example-{n}"):
                st.session_state["pending"] = example
    for turn in history:
        with st.chat_message("user"):
            st.markdown(turn["question"])
        with st.chat_message("assistant"):
            show_reply(turn["reply"], turn["extras"])
    question = st.chat_input(f"Ask about {repo}") or st.session_state.pop("pending", None)
    if not question:
        return
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking (the local model can take a minute)..."):
                reply = client.ask(API_URL, repo, question)
        except client.BackendError as error:
            st.error(str(error))
            return
        extras = fetch_extras(repo, reply)
        show_reply(reply, extras)
        history.append({"question": question, "reply": reply, "extras": extras})


# --- Fix ------------------------------------------------------------------------------

FINAL = {
    "rejected": ("info", "Rejected: nothing was changed."),
    "tests_failed": ("error", "The tests still failed after the last attempt; "
                              "no pull request was opened."),
    "no_fix": ("warning", "The model could not propose a change that applies."),
    "write_failed": ("error", "The write server refused or failed: "),
}


def show_progress(status: str) -> None:
    for column, (step, state) in zip(st.columns(5), fix_progress(status), strict=True):
        column.markdown(f"{ICONS[state]}<br><small>{step}</small>", unsafe_allow_html=True)


def show_card(card: dict) -> None:
    st.subheader(card["title"])
    st.markdown(f"**Attempt {card['attempt']} of {card['max_attempts']}** · "
                f"repository `{card['repo']}` · new branch `{card['branch']}`")
    st.markdown(f"**Why:** {card['reason']}")
    for line in card.get("warnings", []):
        st.error(f"Risky line added, check it before approving: `{line}`")
    st.code(card["diff"], language="diff")
    st.markdown(f"**Tests after approval:** {card['tests']}")


def show_result(fix: dict) -> None:
    if fix["status"] == "pr_opened":
        st.success(f"Draft pull request opened: {fix['pr']['url']} "
                   f"(tests: {fix['test_summary']})")
    else:
        kind, text = FINAL.get(fix["status"], ("warning", f"Finished: {fix['status']}"))
        getattr(st, kind)(text + (fix["error"] if fix["status"] == "write_failed" else ""))
    if fix.get("test_output"):
        with st.expander("Sandbox test output"):
            st.code(fix["test_output"])


def fix_screen() -> None:
    try:
        info = client.fix_info(API_URL)
    except client.BackendError as error:
        st.warning(f"Fixing is off: {error}")
        return
    st.caption(f"Reads {info['repo']}. Writes only draft pull requests to "
               f"{info['target_repo']}, after your approval.")
    task = st.text_area("What is wrong? (for example, the text of an issue)")
    if st.button("Propose a fix", key="propose") and task.strip():
        try:
            with st.spinner("Searching the code and drafting a change..."):
                st.session_state["fix"] = client.start_fix(API_URL, task)
        except client.BackendError as error:
            st.error(str(error))
    fix = st.session_state.get("fix")
    if not fix:
        return
    show_progress(fix["status"])
    if fix["status"] != "waiting_for_approval":
        show_result(fix)
        return
    show_card(fix["card"])
    ask_approval(fix)


def ask_approval(fix: dict) -> None:
    name = st.text_input("Your name (recorded in the approval)", key="approver")
    approve, reject = st.columns(2)
    choice = None
    if approve.button("Approve", key="approve", type="primary"):
        choice = True
    if reject.button("Reject", key="reject"):
        choice = False
    if choice is None:
        return
    if not name.strip():
        st.error("Type your name first: every approval records who approved it.")
        return
    try:
        with st.spinner("Running the tests in the sandbox..." if choice else "Rejecting..."):
            st.session_state["fix"] = client.reply_fix(API_URL, fix["thread_id"], choice,
                                                       name.strip())
    except client.BackendError as error:
        st.error(str(error))
        return
    st.rerun()


# --- Repositories, Safety, Results ----------------------------------------------------

def repos_screen() -> None:
    try:
        status = client.status(API_URL)
    except client.BackendError as error:
        st.error(str(error))
        return
    services = status["services"]
    for column, name in zip(st.columns(3), ["neo4j", "qdrant", "ollama"], strict=True):
        column.metric(name.capitalize(), "up ✅" if services.get(name) else "down ❌")
    st.caption(f"Model: {services.get('model', '?')}")
    rows = [{"Repository": r["repo"], "Pinned commit": r["commit"][:7],
             "Functions": r["functions"] - r["tests"], "Tests": r["tests"],
             "Calls": r["calls"], "Summaries": r["summaries"], "Vectors": r["vectors"]}
            for r in status["repos"]]
    st.dataframe(rows, hide_index=True)


RULES = """
- Every write (branch, file, pull request) needs a signed approval record, checked inside
  the write server. Each record covers exact files and is valid once, for 15 minutes.
- Never the main branch: only new `codegraph/...` branches and draft pull requests.
- Tests run only in the Docker sandbox: no network, time, memory and CPU limits.
- Secrets are masked before any text reaches the model or a log.
"""


def safety_screen() -> None:
    st.markdown(RULES)
    try:
        entries = client.audit(API_URL)
    except client.BackendError as error:
        st.error(str(error))
        return
    if not entries:
        st.info("The audit log is empty: nothing has been approved or written yet.")
        return
    refused = sum(1 for e in entries if e.get("outcome") == "refused")
    shown, approved, refusals = st.columns(3)
    shown.metric("Entries shown", len(entries))
    approved.metric("Approvals", sum(1 for e in entries if e.get("event") == "approved"))
    refusals.metric("Refused writes", refused)
    rows = [{"Time": e.get("time", ""), "Event": e.get("event", ""),
             "Tool": e.get("tool", ""), "Outcome": e.get("outcome", ""),
             "Approved by": e.get("approved_by", ""),
             "Detail": e.get("reason") or json.dumps(e.get("result") or "")[:120]}
            for e in entries]
    st.dataframe(rows, hide_index=True)


NAMES = {"keyword": "Keyword search", "vector": "Vector search (RAG)",
         "graph": "Vector + graph", "agent": "Full CodeGraph agent"}


def pct(value) -> str:
    return "-" if value is None else f"{value:.0%}"


def results_screen() -> None:
    try:
        results = client.results(API_URL)
    except client.BackendError as error:
        st.error(str(error))
        return
    if not results["setups"]:
        st.info("No benchmark results yet: run python -m eval.run_baselines and "
                "python -m eval.run_agent.")
        return
    st.caption("Same questions, same local model, same scoring. Files: "
               + ", ".join(results["files"]))
    rows = [{"Setup": NAMES.get(s["setup"], s["setup"]),
             "Fully correct": f"{s['fully_correct']}/{s['questions']}",
             "Must-cite recall": pct(s["must_cite_recall"]),
             "Retrieval recall": pct(s["retrieval_recall"]),
             "Valid citations": pct(s["valid_citations"]),
             "On target": pct(s["on_target"]),
             "Seconds": round(s["seconds"], 1), "Tool rounds": round(s["tool_rounds"], 1)}
            for s in results["setups"]]
    st.dataframe(rows, hide_index=True)
    st.bar_chart({NAMES.get(s["setup"], s["setup"]): (s["must_cite_recall"] or 0) * 100
                  for s in results["setups"]}, y_label="Must-cite recall (%)",
                 horizontal=True, sort=False)  # keep the setups in their order
    st.subheader("Must-cite recall by kind of question")
    st.dataframe([{"Kind": kind, **{NAMES.get(s, s): pct(v) for s, v in by_setup.items()}}
                  for kind, by_setup in results["by_kind"].items()], hide_index=True)


# --- page -----------------------------------------------------------------------------

st.set_page_config(page_title="CodeGraph", page_icon="🔎", layout="wide")
st.title("CodeGraph")
page = st.sidebar.radio("Mode", PAGES)
st.sidebar.caption("Answers about Python repositories from a code knowledge graph. "
                   "Fixes are drafted only after your approval.")
{"Ask": ask_screen, "Fix": fix_screen, "Repositories": repos_screen,
 "Safety": safety_screen, "Results": results_screen}[page]()
