"""Small pure helpers for the Streamlit screen (tested without Streamlit)."""

FIX_STEPS = ["Search the code", "Propose a change", "Your approval", "Sandbox tests",
             "Draft pull request"]
# status -> (steps done, step that failed or is waiting, how it ended)
FIX_STATES = {
    "waiting_for_approval": (2, "current"),
    "no_fix": (1, "failed"),
    "rejected": (2, "failed"),
    "tests_failed": (3, "failed"),
    "write_failed": (4, "failed"),
    "pr_opened": (5, None),
}
ICONS = {"done": "✅", "current": "⏳", "failed": "❌", "todo": "⬜"}
COLOURS = {"cited": "#f6d68a", "linked": "#d9e6f5", "test": "#d8f0d2"}


def split_citation(citation: str) -> tuple[str, int, int]:
    """"path.py:12" or "path.py:12-14" -> (path, start, end)."""
    path, lines = citation.rsplit(":", 1)
    first, _, last = lines.partition("-")
    return path, int(first), int(last or first)


def code_view(lines: list, start: int, end: int) -> str:
    """Numbered code; the cited lines are marked with ▶."""
    return "\n".join(f"{'▶' if start <= n <= end else ' '} {n:>3} | {text}"
                     for n, text in lines)


def short_name(function_id: str) -> str:
    return function_id.split("::")[-1]


def _quote(text: str) -> str:
    return '"' + text.replace('"', '\\"') + '"'


def graph_dot(graph: dict) -> str:
    """Graphviz DOT text: cited functions in yellow, linked in blue, tests in green."""
    lines = ["digraph {", "rankdir=LR;",
             'node [shape=box, style="rounded,filled", fontname="sans-serif", fontsize=11];']
    for node in graph["nodes"]:
        lines.append(f'{_quote(node["id"])} [label={_quote(short_name(node["id"]))}, '
                     f'fillcolor="{COLOURS.get(node["role"], "white")}", '
                     f'tooltip={_quote(node["id"])}];')
    for edge in graph["edges"]:
        lines.append(f'{_quote(edge["from"])} -> {_quote(edge["to"])} '
                     f'[label="{edge["kind"]}", fontsize=9];')
    return "\n".join(lines + ["}"])


def fix_progress(status: str) -> list[tuple[str, str]]:
    """Each fix step with its state: done, current, failed or todo."""
    done, last = FIX_STATES.get(status, (0, None))
    states = []
    for n, step in enumerate(FIX_STEPS):
        state = "done" if n < done else (last if n == done and last else "todo")
        states.append((step, state))
    return states
