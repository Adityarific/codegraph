"""Toy LangGraph graph that pauses for a human yes/no before applying a change.

    START -> propose -> ask_human -(approved)-> apply  -> END
                                   \\(otherwise)-> reject -> END

`ask_human` calls interrupt(): the run stops, its state is saved under a thread_id,
and it continues only when someone resumes that thread with an answer. Only the exact
value True counts as approval. This is the pattern the real fixer uses in Phase 5.
"""

from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt


class State(TypedDict, total=False):
    request: str
    proposal: str
    approved: bool
    outcome: str


def propose(state: State) -> State:
    return {"proposal": f"Proposed change for: {state['request']}"}


def ask_human(state: State) -> State:
    reply = interrupt({"proposal": state["proposal"]})
    return {"approved": reply is True}


def apply(state: State) -> State:
    return {"outcome": "applied"}


def reject(state: State) -> State:
    return {"outcome": "rejected"}


def route_after_answer(state: State) -> str:
    return "apply" if state["approved"] else "reject"


def build_graph() -> CompiledStateGraph:
    graph = StateGraph(State)
    graph.add_node("propose", propose)
    graph.add_node("ask_human", ask_human)
    graph.add_node("apply", apply)
    graph.add_node("reject", reject)
    graph.add_edge(START, "propose")
    graph.add_edge("propose", "ask_human")
    graph.add_conditional_edges("ask_human", route_after_answer, ["apply", "reject"])
    graph.add_edge("apply", END)
    graph.add_edge("reject", END)
    return graph.compile(checkpointer=InMemorySaver())


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def start(app: CompiledStateGraph, thread_id: str, request: str) -> dict:
    """Run until the graph pauses. The question is in result['__interrupt__']."""
    return app.invoke({"request": request}, _config(thread_id))


def answer(app: CompiledStateGraph, thread_id: str, reply: Any) -> dict:
    """Resume a paused thread with the human's reply and run to the end.

    None is refused: LangGraph cannot resume with None, and "no reply" must never
    move the run forward. The thread stays paused.
    """
    if reply is None:
        raise ValueError("A reply is required to resume; the thread stays paused.")
    return app.invoke(Command(resume=reply), _config(thread_id))
