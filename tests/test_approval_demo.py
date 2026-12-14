import pytest

from src.agent.approval_demo import answer, build_graph, start


@pytest.fixture
def app():
    return build_graph()


def test_pauses_for_approval_before_applying(app):
    result = start(app, "t1", "fix the failing test")
    assert "outcome" not in result
    question = result["__interrupt__"][0].value
    assert "fix the failing test" in question["proposal"]
    assert app.get_state({"configurable": {"thread_id": "t1"}}).next == ("ask_human",)


def test_approval_applies_the_change(app):
    start(app, "t1", "fix the failing test")
    result = answer(app, "t1", True)
    assert result["approved"] is True
    assert result["outcome"] == "applied"


def test_rejection_does_not_apply(app):
    start(app, "t1", "fix the failing test")
    result = answer(app, "t1", False)
    assert result["approved"] is False
    assert result["outcome"] == "rejected"


def test_no_reply_is_refused_and_thread_stays_paused(app):
    start(app, "t1", "fix the failing test")
    with pytest.raises(ValueError, match="reply is required"):
        answer(app, "t1", None)
    state = app.get_state({"configurable": {"thread_id": "t1"}})
    assert state.next == ("ask_human",)
    assert "outcome" not in state.values


@pytest.mark.parametrize("reply", ["yes", 1, 0, {"approved": True}, "True"])
def test_only_exact_true_counts_as_approval(app, reply):
    start(app, "t1", "fix the failing test")
    result = answer(app, "t1", reply)
    assert result["outcome"] == "rejected"


def test_threads_are_independent(app):
    start(app, "first", "change A")
    start(app, "second", "change B")
    answer(app, "first", True)
    second = app.get_state({"configurable": {"thread_id": "second"}})
    assert second.next == ("ask_human",)
    assert "outcome" not in second.values
