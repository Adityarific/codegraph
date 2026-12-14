"""Streamlit chat screen for CodeGraph: ask about a repository, see the answer, its
checked citations and every tool step the agent took.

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


st.set_page_config(page_title="CodeGraph", page_icon="🔎")
st.title("CodeGraph")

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
