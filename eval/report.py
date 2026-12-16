"""Build the Phase 6 results table and charts from the run results.

Usage: python -m eval.report BASELINES.json AGENT.json
Writes docs/results.md (tables) and docs/results-recall.svg (chart).

Metrics, for each setup:
- fully correct: questions where every must-cite function (or commit) was cited
- must-cite recall: share of all must-cite items that were cited
- retrieval recall: share of must-cite functions the search returned (baselines only;
  it shows whether a wrong answer was the search's fault or the model's)
- valid citations: cited path:line that exist in the repository
- on target: valid citations that point inside a must-cite function
- seconds and tool rounds per answer (the model runs locally, so the cost is 0)
"""

import json
import re
import sys
from pathlib import Path

ORDER = ["keyword", "vector", "graph", "agent"]
NAMES = {"keyword": "Keyword search", "vector": "Vector search (RAG)",
         "graph": "Vector + graph", "agent": "Full CodeGraph agent"}
COMMIT = re.compile(r"^[0-9a-f]{40}$")
OUT_TABLE = Path("docs/results.md")
OUT_CHART = Path("docs/results-recall.svg")


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def summarize(rows: list[dict]) -> dict:
    must = sum(len(r["must_cite_found"]) + len(r["must_cite_missing"]) for r in rows)
    found = sum(len(r["must_cite_found"]) for r in rows)
    good = sum(len(r["citations"]) for r in rows)
    bad = sum(len(r["bad_citations"]) for r in rows)
    with_search = [r for r in rows if "retrieved" in r]
    searched = sum(1 for r in with_search
                   for item in r["must_cite_found"] + r["must_cite_missing"]
                   if not COMMIT.match(item))  # commits are not searched for
    return {
        "questions": len(rows),
        "fully_correct": sum(1 for r in rows if not r["must_cite_missing"]),
        "must_cite_recall": _share(found, must),
        "retrieval_recall": (_share(sum(len(r["retrieved"]) for r in with_search), searched)
                             if with_search else None),
        "valid_citations": _share(good, good + bad),
        "on_target": _share(sum(r["on_target_citations"] for r in rows), good),
        "seconds": sum(r["seconds"] for r in rows) / len(rows),
        "tool_rounds": sum(r["tool_rounds"] for r in rows) / len(rows),
    }


def pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def summary_table(rows: list[dict], setups: list[str]) -> str:
    lines = ["| Setup | Questions | Fully correct | Must-cite recall | Retrieval recall "
             "| Valid citations | On target | Seconds per answer | Tool rounds |",
             "|---|---|---|---|---|---|---|---|---|"]
    for setup in setups:
        s = summarize([r for r in rows if r["setup"] == setup])
        lines.append(
            f"| {setup} | {s['questions']} | {s['fully_correct']} "
            f"({s['fully_correct'] / s['questions']:.0%}) | {pct(s['must_cite_recall'])} | "
            f"{pct(s['retrieval_recall'])} | {pct(s['valid_citations'])} | "
            f"{pct(s['on_target'])} | {s['seconds']:.1f} | {s['tool_rounds']:.1f} |")
    return "\n".join(lines)


def by_kind_table(rows: list[dict], setups: list[str]) -> str:
    kinds = list(dict.fromkeys(r["kind"] for r in rows))
    lines = ["| Kind | " + " | ".join(setups) + " |", "|---" * (len(setups) + 1) + "|"]
    for kind in kinds:
        cells = [pct(summarize([r for r in rows if r["setup"] == s and r["kind"] == kind])
                     ["must_cite_recall"]) for s in setups]
        lines.append(f"| {kind} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def bar_chart_svg(title: str, values: dict[str, float]) -> str:
    """A plain horizontal bar chart: one bar per setup, value written at the end."""
    width, bar, gap, left = 560, 26, 14, 170
    height = 40 + len(values) * (bar + gap)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             'font-family="sans-serif" font-size="13">',
             f'<text x="10" y="22" font-weight="bold">{title}</text>']
    for n, (name, value) in enumerate(values.items()):
        y = 36 + n * (bar + gap)
        length = round((width - left - 60) * value)
        parts += [f'<text x="10" y="{y + 18}">{NAMES.get(name, name)}</text>',
                  f'<rect x="{left}" y="{y}" width="{length}" height="{bar}" fill="#3b6ea8"/>',
                  f'<text x="{left + length + 6}" y="{y + 18}">{value:.0%}</text>']
    return "\n".join(parts + ["</svg>"]) + "\n"


def load_rows(paths: list[str]) -> list[dict]:
    rows = []
    for path in paths:
        for r in json.loads(Path(path).read_text()):
            rows.append({"setup": r.get("setup", "agent"), "on_target_citations": 0, **r})
    return rows


def main() -> None:
    rows = load_rows(sys.argv[1:])
    setups = [s for s in ORDER if any(r["setup"] == s for r in rows)]
    recall = {s: summarize([r for r in rows if r["setup"] == s])["must_cite_recall"] or 0
              for s in setups}
    OUT_CHART.write_text(bar_chart_svg("Must-cite recall on the benchmark", recall))
    OUT_TABLE.write_text(
        "# Results\n\n" + summary_table(rows, setups) + "\n\n## Must-cite recall by kind\n\n"
        + by_kind_table(rows, setups) + "\n")
    print(summary_table(rows, setups))


if __name__ == "__main__":
    main()
