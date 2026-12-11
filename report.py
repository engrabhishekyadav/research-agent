"""
report.py - The write_report node: all findings in, one cited Markdown report out.

Findings with NO sources, or whose text has NO citations, are separated out by code.
They never get their own section; they are only mentioned in Limitations.
A follow-up finding is linked to the earlier finding it refines, so the writer
merges the two instead of contradicting itself.
"""
import re

from citations import CITATION, merge_findings
from llm import get_llm
from state import ResearchState

REPORT_PROMPT = """You are a research report writer.
Write a clear, well-structured Markdown report on the topic below, using ONLY the findings provided.

Rules:
- Start with a short "## Executive Summary" (3-4 sentences). Every sentence in it must carry citation numbers like [1] or [1, 2] taken from the findings below.
- Then one "##" section per finding, with a heading that matches the question it answers, rewriting its content in flowing prose.
- Where a finding is marked as a FOLLOW-UP to another finding, merge the two into ONE section. Use the follow-up's facts, and delete any remark in the earlier finding saying that sources do not cover something the follow-up answers.
- End with "## Limitations" listing what the findings did not cover or where evidence is thin.
- Keep the citation numbers like [1] or [1, 2] exactly as they appear. Never invent new numbers.
- Do NOT add facts that are not in the findings. Do NOT write a Sources section (it is added automatically).
- Only claim what a finding's sources actually support. Do not generalise beyond them.
- Do NOT add causal words (because, resulted in, led to, directly, consequently, which encouraged) unless the finding itself states that link. Keep hedges like 'may' or 'potentially': never turn a possibility into a fact, including in the Executive Summary.
- Do NOT call a rule or measure new or recent unless a finding says when it was introduced.
- If a finding only partly answers its question, say so openly instead of renaming the section.
- If a finding contains no concrete facts at all (it only says the sources lack data), do NOT give it a section. Mention that gap only in Limitations.
- Questions listed under "Unanswered" had no usable sources. Do NOT give them sections. Mention them only in Limitations.
- The Limitations section must be consistent with the body: never say a topic has no sources or data if any finding above covers it.
- Do not give two different numbers for the same thing. If findings disagree, say that they differ and cite both.

Topic: {topic}

Findings:
{findings}

Unanswered:
{unanswered}
"""


# Phrases that say "the sources do not cover this". A finding made mostly of such
# sentences has no facts to report, so it belongs in Limitations, not in its own section.
_NEGATIVE = re.compile(
    r"\b(?:do|does|did|could|can)\s*(?:not|n't)\s+(?:\w+\s+){0,2}?"
    r"(?:contain|provide|mention|specify|list|detail|cite|include|give|state|cover|address|"
    r"discuss|report|describe|identify|offer|quantify)\b"
    r"|\bno\s+(?:specific\s+|usable\s+|relevant\s+|direct\s+|concrete\s+)?"
    r"(?:information|data|evidence|sources?|statistics|figures|details|mention)\b"
    r"|\bnot\s+(?:specified|provided|available|mentioned|addressed|covered|stated|reported)\b"
    r"|\black(?:s|ing)?\b",
    re.IGNORECASE,
)


def _mostly_negative(summary: str) -> bool:
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", summary) if len(x.split()) >= 4]
    if not sentences:
        return False
    negative = sum(1 for x in sentences if _NEGATIVE.search(x))
    return negative / len(sentences) > 0.5


def _is_usable(finding: dict) -> bool:
    summary = finding.get("summary", "")
    return (
        bool(finding.get("sources"))
        and bool(CITATION.search(summary))
        and not _mostly_negative(summary)
    )


def write_report_node(state: ResearchState) -> dict:
    print("  writing report...")
    all_findings = state.get("findings", [])
    followups = state.get("followups", {})

    answered = [f for f in all_findings if _is_usable(f)]
    answered_questions = {f["question"] for f in answered}

    # an earlier question counts as covered if a usable follow-up refines it
    covered = {followups[q] for q in answered_questions if q in followups}
    unanswered = [
        f["question"] for f in all_findings
        if not _is_usable(f) and f["question"] not in covered
    ]

    if not answered:
        report = (
            f"# {state['topic']}\n\nNo usable sources were found for any sub-question. "
            "Try again in a few minutes, or rephrase the topic.\n"
        )
        return {"final_report": report}

    findings, sources = merge_findings(answered)

    blocks = []
    for f in findings:
        parent = followups.get(f["question"])
        note = ""
        if parent and parent in answered_questions:
            note = f'FOLLOW-UP to the finding: "{parent}" (merge the two into one section)\n'
        blocks.append(f"### {f['question']}\n{note}{f['summary']}")
    findings_text = "\n\n".join(blocks)
    unanswered_text = "\n".join(f"- {q}" for q in unanswered) or "None"

    body = get_llm(role="smart").invoke(
        REPORT_PROMPT.format(
            topic=state["topic"], findings=findings_text, unanswered=unanswered_text
        )
    ).content

    sources_md = "\n".join(
        f"[{i}] {s['title']} - {s['url']}" for i, s in enumerate(sources, 1)
    )
    report = f"# {state['topic']}\n\n{body}\n\n## Sources\n\n{sources_md}\n"
    return {"final_report": report, "sources": sources}