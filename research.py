"""
research.py - The research node: ONE sub-question in, ONE finding out.

It takes its own small input ({"question": ...}) instead of the whole state,
so many copies can run in parallel using Send.

A finding is only kept if its summary carries citations like [1]. A summary
without citations cannot be checked, so it is re-asked once and then dropped.
"""
import re
from typing import TypedDict

from citations import CITATION
from llm import get_llm
from tools import fetch_page, rank_results, search_web

MAX_PAGES = 3          # pages read per sub-question (protects free quota)
MIN_TEXT_CHARS = 100   # ignore pages with almost no text


class ResearchInput(TypedDict):
    question: str


REWRITE_PROMPT = """Rewrite this research question as a short web search query
(at most 8 words, keywords only, no quotes). Reply with ONLY the query.

Question: {question}"""

SUMMARY_PROMPT = """You are a research assistant. Answer the question using ONLY the sources below.

Rules:
- Write 4-6 sentences of concrete facts (numbers, names, dates where available).
- After each fact, cite the source number like [1] or [2].
- Do NOT add causes, effects or explanations that the sources do not state. Keep hedging words (may, potentially, expected, estimated) exactly as the source uses them.
- Attach each date and number only to the thing the source attaches it to. If you are not sure, leave it out.
- If the sources do not answer the question, say so honestly. Do not invent facts.

Question: {question}

Sources:
{context}
"""

CITE_RETRY_PROMPT = """Rewrite the answer below so that EVERY sentence ends with a citation to the
source number(s) that support it, like [1] or [2, 3]. Remove any sentence that none of the sources support.
Reply with ONLY the rewritten answer.

Sources:
{context}

Answer to fix:
{summary}
"""


# A sentence that stops right before its citation ("... warranty of about [7].") lost its
# key word or number. It cannot be checked and reads badly, so we drop it.
_DANGLING = re.compile(
    r"\b(?:of|about|to|for|at|by|in|on|from|than|with|the|a|an|and|or|approximately|"
    r"around|roughly|nearly|over|under)\s*(?:\[\d+(?:\s*,\s*\d+)*\]\s*)+[.!?]?\s*$",
    re.IGNORECASE,
)


def _drop_dangling(summary: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", summary.strip())
    return " ".join(x for x in sentences if not _DANGLING.search(x))


def _rewrite_query(question: str) -> str:
    """Turn a long question into a short keyword query. Falls back to the original."""
    try:
        text = get_llm(role="fast").invoke(REWRITE_PROMPT.format(question=question)).content
        return (text or "").strip().strip('"').strip()[:120] or question
    except Exception:
        return question


def _empty_finding(question: str) -> dict:
    return {"findings": [{"question": question, "summary": "No usable sources found.", "sources": []}]}


def research_node(state: ResearchInput) -> dict:
    question = state["question"]
    print(f"  researching: {question}")

    # 1) search; if nothing comes back, retry once with a short keyword query
    results = rank_results(search_web(question, max_results=8))
    if not results:
        alt = _rewrite_query(question)
        if alt != question:
            print(f"  retrying with query: {alt}")
            results = rank_results(search_web(alt, max_results=8))

    # 2) read pages (fall back to the search snippet if a page can't be read)
    sources = []
    for r in results:
        if len(sources) >= MAX_PAGES:
            break
        text = fetch_page(r["url"]) or r["snippet"]
        if len(text) < MIN_TEXT_CHARS:
            continue
        sources.append({"title": r["title"], "url": r["url"], "text": text})

    if not sources:
        return _empty_finding(question)

    # 3) summarize with the FAST model
    context = "\n\n".join(
        f"[{i}] {s['title']} ({s['url']})\n{s['text']}" for i, s in enumerate(sources, 1)
    )
    llm = get_llm(role="fast")
    summary = _drop_dangling(llm.invoke(SUMMARY_PROMPT.format(question=question, context=context)).content)

    # 4) a summary without citations cannot be verified: ask once more, then give up
    if not CITATION.search(summary):
        print("  summary had no citations; asking again")
        summary = _drop_dangling(llm.invoke(CITE_RETRY_PROMPT.format(context=context, summary=summary)).content)
        if not CITATION.search(summary):
            print("  still no citations; treating this question as unanswered")
            return _empty_finding(question)

    # 5) return a finding. The reducer in state.py APPENDS it to state["findings"]
    return {
        "findings": [
            {
                "question": question,
                "summary": summary,
                "sources": [{"title": s["title"], "url": s["url"], "text": s["text"]} for s in sources],
            }
        ]
    }