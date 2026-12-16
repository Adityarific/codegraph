# Phase 6: Evaluation

Run on 2026-12-16 and 2026-12-17. All four setups answered the same 40 hand-checked questions
(`eval/questions/benchmark.toml`) about three pinned repositories: psf/requests (15
questions), theskumar/python-dotenv (13) and pallets/itsdangerous (12). They used the same local
model (`qwen2.5-coder:7b` through Ollama, on an M2 MacBook with 16 GB of memory) and the
same scoring. The model runs locally, so the cost per answer is 0.

Raw results: `eval/results/baselines-2026-12-16-keyword-vector-graph.json` and
`eval/results/agent-2026-12-17-before-fixes.json`. The tables below come from
`python -m eval.report <baselines.json> <agent.json>`, which also writes `docs/results.md` and
the chart `docs/results-recall.svg`.

## The four setups

| Setup | What it does |
|---|---|
| Keyword search | Neo4j full-text search over function names and summaries; top 5 functions are shown to the model; one answer |
| Vector search (RAG) | Qdrant nearest neighbours of the question; top 5; one answer |
| Vector + graph | the vector hits plus their callers, callees and tests from the graph; one answer |
| Full CodeGraph agent | the LangGraph agent: search, then any CodeGraph or GitHub tool it chooses, at most 4 tool rounds, with a check that it cites real lines |

## Metrics

- **Fully correct:** the answer cited every function (or commit) that the hand-checked answer needs.
- **Must-cite recall:** the share of all needed functions and commits that the answer cited.
- **Retrieval recall** (baselines only): the share of needed functions that the search returned. It shows whether a miss was caused by the search or by the model.
- **Valid citations:** cited `path:line` that exist in the repository.
- **On target:** valid citations that point inside a needed function.
- **Seconds** and **tool rounds** per answer.

A citation counts only when it names a file and a line. Correct wording without a line does not count (see failure 2).

## Results

![Must-cite recall](results-recall.svg)

| Setup | Fully correct | Must-cite recall | Retrieval recall | Valid citations | On target | Seconds per answer | Tool rounds |
|---|---|---|---|---|---|---|---|
| Keyword search | 0 of 40 (0%) | 4% | 30% | 16% | 75% | 18.4 | 0 |
| Vector search (RAG) | 4 of 40 (10%) | 14% | 44% | 47% | 57% | 23.8 | 0 |
| Vector + graph | 9 of 40 (22%) | 33% | 77% | 64% | 51% | 21.8 | 0 |
| **Full CodeGraph agent** | **20 of 40 (50%)** | **66%** | - | **100%** | 35% | 43.6 | 0.4 |

### Must-cite recall by kind of question

| Kind (questions) | Keyword | Vector | Vector + graph | Agent |
|---|---|---|---|---|
| callers (6) | 0% | 25% | 81% | **100%** |
| impact (4) | 0% | 0% | 64% | **100%** |
| history (4) | 0% | 0% | 0% | **100%** |
| locate (9) | 6% | 25% | 19% | **50%** |
| explain (13) | 9% | 17% | 22% | **30%** |
| tests (4) | 0% | 0% | 0% | **29%** |

## What the results show

1. **Adding the graph helps.** Vector + graph is better than plain vector search on every
   measure. Its search found the needed functions 77% of the time against 44%, and it was
   fully correct twice as often (22% against 10%). The gain comes from callers (25% to 81%)
   and impact (0% to 64%) questions: the answers to these sit one call edge away from what
   the search finds.
2. **The agent helps more.** It got 50% fully correct and 66% recall, about twice the best
   baseline. Every one of its citations exists, because the agent checks its citations and
   asks again once if an answer has none. It is also the only setup that can answer history
   questions, through the GitHub tools.
3. **Using a tool is the difference.** When the agent called at least one tool, it was fully
   correct on 15 of 17 questions. When it answered from the first search alone, it was fully
   correct on only 5 of 23. Most remaining errors are on questions where it did not look
   further.
4. **The price is time.** The agent took 43.6 seconds per answer against about 20 for the
   baselines. It also cites more lines than needed: only 35% of its citations land inside a
   needed function, because it often lists every caller and test a tool returned.

## Five failures explained

**Failure 1: The agent answers from the first search and does not look further** (q06, q13,
q22 and others; 23 of 40 questions had no tool round). Explain and locate questions usually
need two or three functions in different files, and the first search returns only one or two
of them. The model is free to answer without a tool, and in 23 of 40 questions it did. For
example, on q22 (a line that cannot be parsed) the search returned `load_dotenv`, and the
model answered from it without opening `parse_binding`. *Possible fix:* ask the model to
check one neighbour (`get_callers` or `impact_analysis`) before answering explain and locate
questions, or raise the number of search hits for those kinds.

**Failure 2: Correct functions named, but no line cited** (q05, q06, q10, q29). In these
answers the model wrote function ids such as `src/dotenv/main.py::resolve_variables`, which
is the right function for q06, but gave no line number. The checker accepts `path.py:12` and
`path.py::Name:12-14` but not a bare id, so these answers score 0. The once-only "cite
again" note did not fix it, because the model repeated the same form. This failure is partly
in the scoring: a person would accept q06 as half right. *Possible fix:* resolve a bare
function id to its lines from the graph, and count it as a citation.

**Failure 3: A tool call written inside prose is not run** (q05, q29). The agent turns a
reply that is *only* a JSON tool call into a real tool call (needed because
`qwen2.5-coder:7b` does not use Ollama's tool-calling format). On q29 the model wrote a
sentence of reasoning and then the JSON call for `get_callers`. The whole reply was not JSON,
so the call was not run and the reasoning became the final answer. This strictness is
deliberate: a JSON object quoted inside a normal answer must not trigger a tool.
*Possible fix:* also accept one JSON call as the last block of a reply, for tools that exist.

**Failure 4: The graph has no test link through pytest fixtures** (q09, q29 and q38; tests
questions reach only 29%). The tests in q09 call `signer.unsign(...)`, where `signer` is a
pytest fixture. Static parsing with `ast` cannot tell which class `signer` is, so the graph
has no `CALLS` or `TESTS` edge from `TestTimestampSigner.test_max_age` to
`TimestampSigner.unsign`. Every setup that relies on the graph misses these tests. The
question was marked `hard` in advance for this reason. *Possible fix:* resolve the types of
fixture return values (a fixture that returns `partial(TimestampSigner, ...)`), or find test
functions by name as a fallback (`test_*` in a file named after the module).

**Failure 5: The model states behaviour the code does not have** (q22, and keyword-search
answers in general). On q22 the agent said a line that cannot be parsed "will raise a
`ValueError`". The real code catches the error, logs a warning and skips the line
(`src/dotenv/parser.py:178`, `src/dotenv/main.py:35`). The function that shows this was
never retrieved, so the model filled the gap. Keyword search shows the same problem on a
larger scale: it found 30% of the needed functions, yet only 16% of its citations exist,
because the model invented line numbers for code it was not shown. *Possible fix:* this is
why the agent checks every citation against the files (100% valid) and warns when an answer
has none. Answers still need a reader. For grading, a judge could compare each claim with
the cited lines.

## Limits of this evaluation

- **Sample size.** 40 questions and one run per setup. With a temperature of 0 the runs
  repeat, but a 2-point difference between setups is not meaningful.
- **What "correct" means.** It means citing the needed functions. It does not check the
  wording of the answer; that was read by hand only for the failures above.
- **History questions.** The baselines have no git tools, so they score 0 on the 4 history
  questions by design. Without these questions, the agent is fully correct on 16 of 36
  (44%).
- **One small local model.** A larger model would likely call tools more often (failure 1)
  and follow the citation format better (failure 2).
- **Summaries.** The 991 function summaries that keyword and vector search use were written
  by `gemma4:e2b` before the switch to `qwen2.5-coder:7b`.
- **Unsafe actions.** The approval gate and the sandbox are tested separately, with 43 and 19
  tests, and in one full run (draft PR #1 on the fork). This benchmark does not cover them.
