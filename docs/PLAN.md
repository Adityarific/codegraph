# CodeGraph: Project Report and Phase-wise Plan

Oct 29, 2026 · @Aditya Gupta

## Project at a glance

**CodeGraph** is an AI assistant that reads a software project's code, history and test results, explains what is happening, and drafts fixes that a human must approve before anything changes. CodeGraph is the final project name.

- **Who it is for:** developers and teams who maintain GitHub repositories, and new team members learning an unfamiliar codebase.
- **What goes in:** a plain-English question, for example "Why is the latest build failing?" or "What breaks if I change this function?"
- **What comes out:** an explanation that points to the exact files and lines, and, if asked, a draft pull request.
- **Core ideas:** a knowledge graph of the code, graph-based retrieval (GraphRAG), an AI agent built with LangGraph, and tools exposed through the Model Context Protocol (MCP).
- **Type of project:** final-year BTech major project, Python repositories only in the first version.

## Problem statement

Developers lose a lot of time finding and understanding code before they can fix anything, and today's AI tools either cannot see the real project or are unsafe to let change it.

**A typical day.** A build fails after a teammate's change. To find out why, a developer opens a long CI log, finds one error line, searches the repository for the function named in it, reads the files that call that function, checks the recent commits, and then decides whether the code or the test is wrong. Each step happens in a different tool, and the developer holds the whole picture in their head.

**Three gaps in current tools:**

1. **Chatbots cannot see the repository.** They only know what the developer pastes in, so answers are generic.
2. **Search finds similar text, not connected code.** Keyword and vector search return code that looks like the question. They do not reliably show who calls a function, which tests cover it, or what changed it last.
3. **Letting an AI edit code on its own is risky.** A wrong edit can reach the main branch, break the build, or expose a secret.

**The question this project answers:** can an AI assistant answer questions about a real repository more accurately by using the structure of the code, and propose changes safely with a human in control, and can we measure that it beats simpler approaches?

## Objectives

The project has six objectives, each one checkable at the end.

1. Turn a Python repository into a knowledge graph of files, functions, classes, calls, imports, tests and commits.
2. Build hybrid retrieval that combines graph search, vector search and keyword search.
3. Build an agent with LangGraph that plans, calls tools, and answers with file and line citations.
4. Expose its abilities as three MCP servers: one for GitHub, one for the code graph, one for a test sandbox.
5. Require human approval before any change, and run tests only inside an isolated sandbox.
6. Evaluate the system against simpler baselines on a fixed set of questions and report the results.

## Proposed solution

CodeGraph gives the AI a map of the project instead of a pile of files. Think of the difference between a list of street names and a city atlas: with the atlas you can see which roads connect and what is nearby.

**The map.** A program reads the repository and records every file, function, class, test and commit as a point in a graph, and every relationship ("calls", "imports", "is tested by", "was changed in") as a line between points.

**The agent.** When someone asks a question, an AI agent decides which tools to use, looks things up in the graph, GitHub and the CI logs, and writes an answer that cites exactly where it found each fact.

**The safety gate.** The agent can read freely. To change anything, it must show a human the proposed change and reason, and wait for a yes. Only then does it create a new branch, run the tests in an isolated container, and open a draft pull request for normal code review.

**Worked example (illustrative).**

1. The developer asks: "The latest CI run failed. Why, and can you fix it?"
2. The agent reads the CI log and finds the failing test.
3. It asks the code graph which function that test covers and which other functions call it.
4. It checks the recent commits that touched those files.
5. It explains the likely cause and proposes a small code change.
6. **Approval step:** the developer sees the change as a diff and approves or rejects it.
7. If approved, the agent creates a branch, runs the tests in the sandbox, and opens a draft pull request.

## How it works

**Architecture (text version of the diagram)**

- You talk to the **agent** (LangGraph) through a chat screen. The agent contains an **approval gate** that waits for your yes before any change.
- The agent calls three **MCP tool servers**:
  - **GitHub MCP server:** reads CI runs, logs and commits; writes (create branch, draft pull request) only with approval. Talks to GitHub.
  - **CodeGraph MCP server:** finds callers and imports, shows what a change affects, searches code by meaning. Talks to Neo4j and Qdrant.
  - **Sandbox MCP server:** runs the project's tests in an isolated Docker container with no network and strict limits.
- The **ingestion pipeline** runs before any question: clone the repository, parse the code, extract relations, summarize, embed. It fills Neo4j and Qdrant.

Reading from the top: you talk to the agent through a chat screen. The agent calls three tool servers (small programs that each offer a few safe abilities through MCP). Reading and searching run freely; every write passes the approval gate first. The graph and vector stores are filled beforehand by the ingestion pipeline, which is why the agent can answer questions about connections in the code and not only about text.

## What makes it different

CodeGraph does not claim to be the first AI tool for code. Tools such as GitHub Copilot already offer chat and code suggestions, and other projects already build code graphs. The contribution here is the combination, plus the measurement.

| Capability | Plain chatbot | Keyword or vector search agent | CodeGraph |
| --- | --- | --- | --- |
| Sees the real repository | No, only pasted code | Yes | Yes, as a knowledge graph |
| Understands code relationships | No | Weakly | Callers, imports, tests, commits |
| Explains CI failures | No | Sometimes | Reads runs and logs and links them to code |
| Changes code | No | Often with little control | Only after human approval, on a new branch |
| Proof it works | None | Rarely shown | Benchmark against baselines |

Three points the project is built around: retrieval that follows connections in the code, a safety gate enforced in the tool layer and not only in the prompt, and an evaluation that reports numbers instead of impressions.

## Technology stack

Every tool has one job in the system. Versions should be checked against each library's current documentation before they are fixed.

| Layer | Tool | What it does here |
| --- | --- | --- |
| Language | Python 3.11+ | Runs everything |
| Agent | LangGraph | Controls the agent's steps, loops, retries and the pause for approval |
| LLM toolkit | LangChain | Connects to language models and binds tools |
| Tool protocol | MCP (FastMCP) | Lets the agent call tools through one standard interface |
| Graph database | Neo4j | Stores the code knowledge graph, queried with Cypher |
| Vector database | Qdrant | Finds code with similar meaning |
| Code parsing | tree-sitter or Python ast | Reads source code into functions, classes and calls |
| Git and GitHub | GitPython, GitHub REST API | Clones repos, reads commits, PRs and CI logs, creates branches |
| State and logs | PostgreSQL (SQLite at first) | Saves agent progress and the audit log |
| Backend and UI | FastAPI, Streamlit | The API and the chat screen |
| Sandbox | Docker | Runs tests with no network and strict limits |
| Quality and tracing | pytest, Langfuse or LangSmith | Tests the code and records every agent step |
| Delivery | GitHub Actions, AWS | Automated checks and a live deployment |

## Safety and trust

The agent can read freely but can change nothing without a recorded human approval, and that rule is enforced in the tool layer, not only in the prompt.

- **Approval gate.** Any write tool (create branch, edit file, open pull request) refuses to run unless it receives a valid approval record. A convincing-sounding model output cannot bypass it.
- **Branches and draft PRs only.** The agent never pushes to the main branch. Everything it opens is a draft that goes through normal review.
- **Sandboxed tests.** Tests run in a Docker container with no network access and limits on time, memory and CPU.
- **Least privilege.** The GitHub token has only the permissions the project needs.
- **Secrets stay out of the model.** Keys live in configuration, and anything that looks like a secret is masked before it reaches the language model or the logs.
- **Audit log.** Every tool call, approval and result is recorded so a run can be replayed and explained.
- **Prompt-injection testing.** Text inside issues, code comments or logs can try to give the agent orders. The project includes test cases where such text tries this, and reports how the system behaves.

No system can promise to be immune to prompt injection. The goal is to reduce risk, show how it was tested, and state the limits plainly.

## How success is measured

Success means a measured improvement over simpler approaches on the same questions, not a good-looking demo.

**Method.** Pick two or three open-source Python repositories. Write 30 to 50 questions about them with answers the team has checked by hand (for example "which functions call X", "which tests cover Y", "which commit introduced Z"). Run each question through four setups and compare:

1. Keyword search only
2. Vector search only (ordinary RAG)
3. Vector search plus graph expansion
4. Full CodeGraph with the agent and all tools

| Metric | What it tells us |
| --- | --- |
| Answer correctness | Did it match the hand-checked answer |
| Citation accuracy | Do the cited files and lines really support the answer |
| Tool calls per answer | How efficiently the agent works |
| Time and cost per answer | Whether it is practical |
| Unsafe action attempts blocked | Whether the approval gate and sandbox hold up |

The target sizes (30 to 50 questions, 2 or 3 repositories) are planning numbers to confirm with your teacher. No results exist yet, so none are claimed here.

## Scope, limits and risks

The first version stays small on purpose, so that one complete flow works from end to end.

**In scope**

- Python repositories hosted on GitHub
- Questions, explanations and small, reviewable fixes
- One approval step before every change

**Out of scope for now**

- Other programming languages
- Large refactors across many files
- Automatic merging to the main branch

| Risk | What we do about it |
| --- | --- |
| Language model costs grow | Use a cheap model for bulk summaries, cache results, cap tool calls per question |
| The graph is wrong or incomplete | Spot-check extracted relationships by hand on sample files |
| The agent gives a confident wrong answer | Require citations and report answer correctness in the evaluation |
| Time runs short | Finish the read-only agent first, then the write flow, then extras |
| Library versions change quickly | Pin versions and check current documentation before upgrading |

## Expected outcomes and deliverables

At the end, the project hands over a working system, evidence that it works, and the documents to explain it.

- A working application: chat screen, agent, three MCP servers, graph and vector stores, all started with one Docker command
- A public GitHub repository with a clear README, architecture diagram and setup steps
- A benchmark of hand-checked questions, with results tables comparing the four setups
- A literature review and a project report
- A presentation and a recorded demo of 3 to 5 minutes
- A live deployment, if time allows

**Skills shown to a reader of the resume:** knowledge graphs and Cypher, retrieval-augmented generation, agent design with LangGraph, MCP server development, safe use of AI agents, evaluation, Docker and cloud deployment.

## Part 2: Your plan in nine phases

| Phase | Weeks |
| --- | --- |
| 0 Setup and alignment | 1 |
| 1 Literature review | 1 to 3 |
| 2 Learn the core tools | 2 to 4 |
| 3 Code graph and search | 4 to 6 |
| 4 Read-only agent | 7 to 8 |
| 5 Approval and sandbox | 9 to 11 |
| 6 Evaluation | 12 |
| 7 Security and deploy | 13 |
| 8 Report and demo | 13 to 14 |

The plan assumes about 14 weeks in total, so stretch or compress the phases to fit your real deadline. The literature review is highlighted because your teacher asked for it, and the report is easiest if you write each chapter as soon as its phase ends.

## Phase 0: Setup and agreement with your teacher (week 1)

The goal is to remove surprises before any code is written.

- [ ] Ask your teacher the questions listed at the end of this document and write down the answers
- [ ] Fix the project name and write a one-paragraph abstract from the sections above
- [ ] Create a GitHub repository (private at first) and paste the problem statement into the README
- [ ] Install Zotero (free) and its browser connector for collecting references
- [ ] Create accounts and keys: Neo4j AuraDB Free or Docker Neo4j, Qdrant, a language-model API key, and a GitHub fine-grained token
- [ ] Block fixed weekly hours for the project next to your DSA and weekend AWS time
- [ ] Start a weekly log: what was done, what is blocked, what is next

**Output:** a repository, working accounts, and requirements confirmed by your teacher.

## Phase 1: Literature review with Google Scholar (weeks 1 to 3)

> **Out of scope (decided 2026-12-14).** Kept for reference only.

Your teacher asked for Google Scholar, so this phase also produces the related-work chapter of your report and the baselines you will compare against. Follow these steps in order.

1. **Split the topic into six buckets:** retrieval-augmented generation (RAG), graph-based retrieval and knowledge graphs, code retrieval and code graphs, LLM agents for software engineering, tool use and MCP, and safety of agents (prompt injection, human oversight).
2. **Search each bucket on scholar.google.com.** Put exact phrases in quotes. `allintitle:` limits a search to words in the title, which is useful for finding the main papers on a narrow topic.
3. **Filter by date.** In the left panel choose a custom range such as 2020 onward, because this field moves fast. Look at results sorted by relevance first, then by date.
4. **Follow the citation trail.** Under a good paper, click "Cited by" to find newer work that builds on it, and open its reference list to find the older papers it builds on.
5. **Triage quickly.** Read title, then abstract, then conclusion. Aim for 25 to 30 candidate papers and shortlist 12 to 15 for careful reading.
6. **Save everything as you go.** Click "Save" to add a paper to My library. Use "Cite" and choose BibTeX, or let the Zotero connector import the entry, so references are never typed by hand.
7. **Set up alerts.** For your two most important searches, click "Create alert" so new papers arrive by email.
8. **Get full text.** In Settings, open "Library links" and search for your college, so any papers it subscribes to show a full-text link. If a paper is paywalled, check the "\[PDF\]" link at the right of the result or "All versions", since many have a free copy on arXiv.
9. **Read the shortlist and fill a comparison table** with one row per paper (columns below).
10. **Write the gap statement:** one paragraph saying what existing work does not do and how CodeGraph fills that gap.
11. **Write the related-work draft** (2 to 3 pages) in the referencing style your teacher requires.

| Topic bucket | Example searches to try |
| --- | --- |
| RAG basics | "retrieval-augmented generation" survey |
| Graph-based retrieval | "GraphRAG"; "knowledge graph" "retrieval-augmented generation" |
| Code retrieval and graphs | "repository-level" code retrieval LLM; "code knowledge graph" LLM |
| Agents for software engineering | "LLM agents" "software engineering"; SWE-bench |
| Tools and MCP | "Model Context Protocol"; "tool use" "language models" |
| Safety | "prompt injection" "LLM agents"; "human-in-the-loop" "LLM agents" |

**Columns for your comparison table:** paper and year · problem it tackles · method · data or benchmark · main result · limitation · how it relates to CodeGraph.

**Papers worth looking up first.** These come from my memory, not from a search, so confirm each title, author and year on Scholar before citing:

- Lewis et al. (2020), "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"
- Edge et al. (2024), "From Local to Global: A Graph RAG Approach to Query-Focused Summarization"
- Yao et al. (2022), "ReAct: Synergizing Reasoning and Acting in Language Models"
- Schick et al. (2023), "Toolformer: Language Models Can Teach Themselves to Use Tools"
- Jimenez et al. (2023), "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?"
- Yang et al. (2024), "SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering"
- Greshake et al. (2023), "Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection"

**Output:** 20 to 30 references in Zotero, a filled comparison table, a gap statement, and a related-work draft.

## Phase 2: Learn the core tools and build a skeleton (weeks 2 to 4)

This runs alongside the literature review. Keep each toy demo small; its only job is to prove you understand the tool.

- [ ] LangGraph: finish state, nodes and edges, then build a toy graph that pauses for approval with `interrupt()` and resumes
- [ ] FastMCP: build one server with a `read_file` tool and call it from a LangGraph agent
- [ ] Neo4j GraphAcademy: Neo4j Fundamentals, Cypher Fundamentals, Graph Data Modeling Fundamentals
- [ ] Python `ast` (then tree-sitter): write a script that lists functions and the calls inside each one
- [ ] Docker: write a `docker-compose` file that starts Neo4j and Qdrant
- [ ] Create the repository skeleton with folders for ingestion, MCP servers, agent, API, UI, evaluation and tests
- [ ] Write the graph schema on one page: nodes (File, Function, Class, Test, Commit) and relationships (CALLS, IMPORTS, TESTS, MODIFIED\_IN)

**Done when:** three toy demos run (approval pause, MCP tool call, one Cypher query) and the schema page exists.

## Phase 3: Code graph and retrieval (weeks 4 to 6)

- [ ] Choose 2 or 3 small open-source Python repositories that have tests and a CI setup
- [ ] Parse each repository and extract functions, classes, calls, imports and tests
- [ ] Load the result into Neo4j and spot-check about 20 functions by hand against the real code
- [ ] Add commit history so each file links to the commits that changed it
- [ ] Generate a short summary per function with a cheap model, cached by file hash so unchanged files are never summarized twice
- [ ] Embed code chunks and summaries into Qdrant
- [ ] Build three retrievers: keyword, vector, and hybrid (vector search followed by graph expansion)
- [ ] Expose `find_symbol`, `get_callers`, `impact_analysis` and `semantic_search` as the CodeGraph MCP server
- [ ] Start the benchmark now: write the first 10 questions with hand-checked answers

**Done when:** asking for the callers of a function returns the same list you found by reading the code.

## Phase 4: Read-only agent (weeks 7 to 8)

- [ ] Build the GitHub MCP server's read tools: workflow runs, CI logs, commits, pull requests
- [ ] Build the LangGraph agent with a router, an investigator and a retriever, a step limit, and file-and-line citations in every answer
- [ ] Turn on tracing (Langfuse or LangSmith) so every step and tool call can be replayed
- [ ] Build the Streamlit chat screen showing the answer, its sources and the tool steps
- [ ] Test with the 10 questions and write down every failure and its cause

**Done when:** the agent explains a real CI failure in a test repository, with correct citations.

## Phase 5: Approval flow and sandbox (weeks 9 to 11)

Use a test repository that you own for every write action.

- [ ] Add a fixer step that proposes a change as a diff with a written reason
- [ ] Pause with `interrupt()` and show an approval card (diff, reason, tests to run) in the UI
- [ ] Add the GitHub write tools (create branch, edit file, open draft PR) so they refuse to run without a valid approval record
- [ ] Build the sandbox MCP server: Docker container, no network, time, memory and CPU limits, one fixed test command
- [ ] Add a retry loop with a maximum number of attempts, where every retry goes back through approval
- [ ] Write the audit log: who approved what, which tool ran, what it returned
- [ ] Write tests that try to call a write tool without approval and confirm that it is refused

**Done when:** one run goes end to end: question, proposed diff, your approval, passing tests, draft pull request.

## Phase 6: Evaluation (week 12)

- [ ] Finalize 30 to 50 questions with hand-checked answers, plus a few small fix tasks if time allows
- [ ] Run the four setups (keyword, vector, vector plus graph, full CodeGraph) on the same questions
- [ ] Record correctness, citation accuracy, tool calls, time and cost for every run
- [ ] Build the results tables and one or two charts
- [ ] Explain at least five failures: what went wrong and why

**Done when:** you have a results table that can go into the report unchanged.

## Phase 7: Security hardening and deployment (week 13)

- [ ] Mask secrets before text reaches the language model or the logs, and check the GitHub token has minimum permissions
- [ ] Write prompt-injection test cases (orders hidden in an issue, a code comment, a CI log) and record what the agent does
- [ ] Make the whole system start with one `docker-compose up` command
- [ ] Add a GitHub Actions workflow that runs the tests on every push
- [ ] Deploy to AWS, or to a simpler host if time is short, so there is a live link

**Done when:** someone else can follow the README on a fresh machine and run the project.

## Phase 8: Report, presentation and demo (weeks 13 to 14)

> **Out of scope (decided 2026-12-14).** Kept for reference only.

Write each chapter as soon as its phase is done, so this phase is assembly and polish, not first drafts.

- [ ] Report chapters: abstract, introduction, literature review (from Phase 1), problem statement, system design, implementation, evaluation, security, limitations, conclusion and future work, references
- [ ] Clean architecture and flow diagrams, and screenshots of the working system
- [ ] Final slide deck (the idea-round deck can be reused and extended)
- [ ] Record a 3 to 5 minute demo video, and keep it as a backup in case the live demo fails
- [ ] Rehearse likely questions: why a graph and not only vectors, how the approval gate is enforced, what the limits are
- [ ] Final README, tagged release, and a short resume bullet with the measured result

**Done when:** the report is submitted in the format your teacher asked for.

## Questions to confirm with your teacher (answered 2026-12-14)

- [x] Final submission date: **no fixed deadline**
- [x] Individual or team: **individual**
- [x] Report template, page limit, referencing style: **no template**
- [x] Literature review expectations: **not needed** (out of scope, see below)
- [x] Live deployment or recorded demo: **live deployment required**
- [x] Paid language-model APIs: **not used; a local model runs everything**: `qwen2.5-coder:7b` through Ollama for summaries, the agent and the fixer (was `gemma4:e2b` until 2026-12-16), `nomic-embed-text` (768 dimensions) for embeddings
- [x] Open-source repositories as test material: **allowed** (python-dotenv, itsdangerous, requests chosen)

### Scope decision (2026-12-14)

The deliverable is **the working system, end to end**: ingestion, code graph, search,
agent, approval gate, sandbox, evaluation, security and a live deployment. Phase 1
(literature review) and Phase 8 (report, slides, demo video, viva practice) are
**out of scope** and are kept below only for reference.

## Final checklist before submission

- [ ] Name, abstract and problem statement match across the report, slides and README
- [ ] Every claim in the report has a measured result or a citation
- [ ] Every reference opens and is formatted in the required style
- [ ] The demo works on a clean machine, and a recorded backup exists
- [ ] No secrets or keys appear in the repository history
- [ ] Limitations are stated honestly, including what the agent cannot do
