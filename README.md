# Research Agent

![CI](https://github.com/engrabhishekyadav/research-agent/PO/actions/workflows/ci.yml/badge.svg)

A **LangGraph** research agent that plans a topic, researches it on the web in parallel, reviews its own findings, writes a cited report, and then fact-checks that report against its sources. It runs entirely on **free** LLM APIs and free web search, with a FastAPI backend that streams progress and a React UI.

<!-- Add a screenshot or a short demo GIF here: ![demo](docs/demo.gif) -->

## What it does

1. **Plan:** turns a topic into 4 sub-questions.
2. **Approve (optional):** the graph pauses so a human can edit the plan (human-in-the-loop).
3. **Research:** one researcher per sub-question runs in parallel: search, read pages, write a cited summary.
4. **Reflect:** the agent judges whether the findings cover the topic and, if not, researches the gaps (one extra round, capped).
5. **Write:** merges the findings into one Markdown report with a de-duplicated source list.
6. **Verify:** checks every sentence against the text of the sources it cites and reports a support rate.

A typical run takes about 2 minutes and about 14 LLM requests, and costs nothing.

## Architecture

```mermaid
flowchart TD
    T([Topic]) --> P[plan]
    P --> H{{approve_plan<br/>human review}}
    H --> R1[research Q1]
    H --> R2[research Q2]
    H --> R3[research Qn]
    R1 --> F[reflect]
    R2 --> F
    R3 --> F
    F -->|gaps found, max 1 extra round| G[research follow-ups]
    G --> F
    F -->|sufficient| W[write_report]
    W --> V[verify]
    V --> D([Report + verification])
```

LangGraph concepts used: shared **state with a reducer** (parallel results are appended), **`Send`** for parallel fan-out and fan-in, a **conditional edge** that loops with a hard cap, **structured output** (Pydantic), **`interrupt` / `Command(resume=...)`** for human approval, and a **SQLite checkpointer** so runs can be saved and resumed.

## Engineering for free tiers

- **LLM fallback chain:** one `get_llm()` tries Gemini, then Groq, then OpenRouter when a provider returns a rate-limit or server error. "Smart" and "fast" model roles keep cheap work (summaries) away from the strong model.
- **Search that survives blocking:** searches are spaced out across parallel researchers, retried with backoff, and rewritten into a short keyword query if they return nothing.
- **Sources ranked by type:** government, university and major-press domains are read first; social and user-content sites last (a heuristic list in `tools.py`).
- **Guards in code, not prompts:** summaries without citations are re-asked and then dropped; sentences cut off before their citation are removed; findings that only say "the sources do not cover this" go to Limitations; follow-up questions are linked to the finding they refine so the writer can merge them.
- **One run at a time:** a semaphore keeps the API from running several research jobs at once against free-tier limits.

## Evaluation

The agent was run on 10 topics per version. `eval.py` records time, LLM requests, sources, source types and sentence-level support. `compare.py` compares versions topic by topic.

| 10 topics | Baseline | v2 (prompt changes) |
|---|---|---|
| Sentences fully supported by their cited source | 91.6% | 92.0% |
| Fully or partly supported | 98.2% | 97.0% |
| Sources per report | 11.2 | 11.4 |
| Sources from high-authority domains* | 45.5% | 46.4% |
| LLM requests per run | 14.2 | 14.4 |
| Seconds per run | 111 | 130 |

- **v2 vs baseline:** the paired difference in strict support is +0.4 points (95% interval -7.6 to +8.4), so **no clear difference**. Run-to-run noise is large: the same topic can swing by more than 20 points.
- **Manual check:** 20 randomly sampled cited sentences were checked by hand against the cited pages (`spotcheck.py`); all 20 matched.
- \*The list of high-authority domains was extended after these runs, so newer runs are not directly comparable on this metric.

## Known limitations

- **"Supported" does not mean "true".** It means a free LLM judged the cited page to say it. The check is per sentence, so it misses contradictions between sections and numbers from different sources merged into one claim (for example, a household saving figure next to a much larger commercial one).
- **Relevance is not measured.** Reports sometimes drift from the question (for example, from small startups to the wider AI industry) while every sentence stays "supported".
- **Source quality varies.** Search is free DuckDuckGo, and many results on commercial topics are vendor blogs, so figures such as payback periods are often vendor claims.
- **Limited reading.** Only the first ~3,000 characters of up to 3 pages per question are read.
- **Prompt rules are not guarantees.** Free models still add unstated causes or mix up details now and then.
- **Live progress is held in memory.** After a server restart, saved runs can be read and resumed from the checkpoint database, but the event history of a run in progress is lost.

## Quick start

Requires Python 3.12+ and Node 20+ (for the UI). You need two free API keys: [Google AI Studio](https://aistudio.google.com/apikey) (Gemini) and [Groq](https://console.groq.com/keys).

```bash
git clone https://github.com/YOUR-USERNAME/YOUR-REPO.git
cd YOUR-REPO
python -m venv .venv
.venv\Scripts\activate            # Windows (cmd). On macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env   - then add your keys
```

Free-tier model names change often. If you get a 404 "model not found", check which models your key can use and update the names in `.env`.

**Command line**
```bash
python main.py "Rooftop solar adoption for households in India"
python main.py --list                 # saved runs
python main.py --resume <run id>      # continue a saved run
```

**API and UI** (two terminals)
```bash
uvicorn server:app --port 8000        # backend + a simple demo page at http://localhost:8000
cd ui && npm install && npm run dev   # React UI at http://localhost:5173
```

**Tests** (no API keys needed)
```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## API

| Endpoint | Purpose |
|---|---|
| `POST /runs` | Start a run (`{"topic": "...", "require_approval": true}`) |
| `GET /runs/{id}/events` | Live progress as Server-Sent Events |
| `POST /runs/{id}/approve` | Approve or edit the plan and resume the paused graph |
| `GET /runs/{id}` | Status, plan or finished report |
| `POST /runs/{id}/resume` | Continue an unfinished run |
| `GET /runs` | List saved runs |

## Project layout

| Path | What it does |
|---|---|
| `llm.py` | LLM access with the provider fallback chain |
| `state.py`, `graph.py` | Shared state and the graph wiring |
| `nodes.py`, `research.py`, `reflect.py`, `report.py`, `verify.py`, `approve.py` | The graph nodes |
| `tools.py`, `citations.py` | Web search and reading, source ranking, citation merging |
| `main.py` | Command-line runner with saved runs and plan approval |
| `server.py`, `demo.html` | FastAPI backend with SSE streaming |
| `ui/` | React + Vite front end |
| `eval.py`, `compare.py`, `spotcheck.py`, `apply_v2.py` | Evaluation harness and tools for manual checking |
| `tests/` | Unit tests plus graph tests with fake LLMs and a fake web |

## Tech stack

LangGraph, LangChain (OpenAI-compatible clients), Pydantic, FastAPI, SQLite, React, Vite, pytest, GitHub Actions. LLMs: Gemini and Groq free tiers. Search: DuckDuckGo (`ddgs`) and `trafilatura`.