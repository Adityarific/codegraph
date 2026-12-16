"""Streamlit screen for CodeGraph.

- Ask: ask about a repository, see the answer, its checked citations and every tool step.
- Fix: describe a bug, read the proposed change on the approval card, approve or reject.
  On approval the tests run in the sandbox and a draft pull request is opened.

Usage: streamlit run ui/app.py      (start the backend first: python -m src.api.app)
"""

import json
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `ui` can be imported
from ui import client  # noqa: E402

API_URL = os.environ.get("CODEGRAPH_API_URL", "http://127.0.0.1:8000")


def show_reply(reply: dict) -> None:
    st.markdown(reply["answer"])
    if reply["citations"]:
        st.caption("Checked citations: " + ", ".join(reply["citations"]))
    if reply["warning"]:
        st.warning(reply["warning"])
    for step in reply["tool_steps"]:
        label = f"{'⚠️ ' if step['error'] else ''}Tool: {step['tool']}"
        with st.expander(label):
            st.code(json.dumps(step["args"], indent=1), language="json")
            st.code(step["result"])


FINAL = {
    "rejected": ("info", "Rejected: nothing was changed."),
    "tests_failed": ("error", "The tests still failed after the last attempt; "
                              "no pull request was opened."),
    "no_fix": ("warning", "The model could not propose a change that applies."),
    "write_failed": ("error", "The write server refused or failed: "),
}


def show_card(card: dict) -> None:
    st.subheader(card["title"])
    st.markdown(f"**Attempt {card['attempt']} of {card['max_attempts']}** · "
                f"repository `{card['repo']}` · new branch `{card['branch']}`")
    st.markdown(f"**Why:** {card['reason']}")
    st.code(card["diff"], language="diff")
    st.markdown(f"**Tests after approval:** {card['tests']}")


def show_result(fix: dict) -> None:
    if fix["status"] == "pr_opened":
        st.success(f"Draft pull request opened: {fix['pr']['url']} "
                   f"(tests: {fix['test_summary']})")
        return
    kind, text = FINAL.get(fix["status"], ("warning", f"Finished: {fix['status']}"))
    getattr(st, kind)(text + (fix["error"] if fix["status"] == "write_failed" else ""))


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
    if fix["status"] != "waiting_for_approval":
        show_result(fix)
        return
    show_card(fix["card"])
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


st.set_page_config(page_title="CodeGraph", page_icon="🔎")
st.title("CodeGraph")

if st.sidebar.radio("Mode", ["Ask", "Fix"]) == "Fix":
    fix_screen()
    st.stop()

try:
    repos = client.list_repos(API_URL)
except client.BackendError as error:
    st.error(str(error))
    st.stop()

repo = st.selectbox("Repository", repos)
history = st.session_state.setdefault("history", [])

for turn in history:
    with st.chat_message("user"):
        st.markdown(turn["question"])
    with st.chat_message("assistant"):
        show_reply(turn["reply"])

question = st.chat_input(f"Ask about {repo}")
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking (the local model can take a minute)..."):
                reply = client.ask(API_URL, repo, question)
        except client.BackendError as error:
            st.error(str(error))
        else:
            show_reply(reply)
            history.append({"question": question, "reply": reply})
