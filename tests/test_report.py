"""The results table and chart built from run results (no services needed)."""

from eval.report import bar_chart_svg, by_kind_table, summarize, summary_table


def row(setup, qid, kind, found, missing, good, bad=0, on=0, seconds=10.0, rounds=0,
        retrieved=None):
    r = {"setup": setup, "id": qid, "kind": kind, "seconds": seconds, "tool_rounds": rounds,
         "citations": [f"a.py:{n}" for n in range(good)],
         "bad_citations": [f"b.py:{n}" for n in range(bad)],
         "on_target_citations": on, "must_cite_found": found, "must_cite_missing": missing}
    if retrieved is not None:
        r["retrieved"] = retrieved
    return r


ROWS = [
    row("vector", "q1", "callers", ["f"], ["g"], good=2, bad=2, on=1, seconds=4, retrieved=["f"]),
    row("vector", "q2", "locate", ["h"], [], good=1, on=1, seconds=6, retrieved=["h"]),
    row("agent", "q1", "callers", ["f", "g"], [], good=4, on=2, seconds=30, rounds=2),
    row("agent", "q2", "locate", [], ["h"], good=0, seconds=10, rounds=0),
]


def test_summarize_computes_the_metrics_of_one_setup():
    s = summarize([r for r in ROWS if r["setup"] == "vector"])
    assert s["questions"] == 2
    assert s["fully_correct"] == 1  # q2 found everything
    assert s["must_cite_recall"] == 2 / 3
    assert s["retrieval_recall"] == 2 / 3
    assert s["valid_citations"] == 3 / 5
    assert s["on_target"] == 2 / 3
    assert s["seconds"] == 5
    assert s["tool_rounds"] == 0


def test_agent_has_no_retrieval_recall():
    assert summarize([r for r in ROWS if r["setup"] == "agent"])["retrieval_recall"] is None


def test_summary_table_has_one_row_per_setup_in_order():
    table = summary_table(ROWS, ["vector", "agent"])
    lines = table.splitlines()
    assert lines[0].startswith("| Setup |")
    assert lines[2].startswith("| vector | 2 | 1 (50%) | 67% |")
    assert lines[3].startswith("| agent | 2 | 1 (50%) | 67% | - |")


def test_by_kind_table_shows_recall_per_question_kind():
    table = by_kind_table(ROWS, ["vector", "agent"])
    assert "| callers | 50% | 100% |" in table
    assert "| locate | 100% | 0% |" in table


def test_bar_chart_is_svg_with_one_bar_and_label_per_value():
    svg = bar_chart_svg("Recall", {"vector": 0.5, "agent": 0.75})
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert svg.count("<rect") == 2
    assert ">50%<" in svg and ">75%<" in svg
