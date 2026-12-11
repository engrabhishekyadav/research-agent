"""
verify.py - The agent fact-checks its own report.

For each report section, ONE LLM call receives:
  - the numbered sentences of that section
  - the text excerpts of the sources those sentences cite
and labels every sentence:
  supported      every factual claim appears in the cited excerpts
  partial        part is supported, part goes beyond the sources
  unsupported    the cited excerpts do not support it
  uncited_claim  states a specific fact but has no citation
  not_a_claim    not a factual claim (e.g. "the sources do not quantify...")

Sections are checked one after another (not in parallel) to stay inside
free-tier token-per-minute limits.
"""
import re
from typing import Literal

from pydantic import BaseModel, Field

from citations import CITATION
from llm import get_structured_llm
from state import ResearchState

SKIP_SECTIONS = {"limitations", "sources", "automated verification"}
FACTUAL = ("supported", "partial", "unsupported", "uncited_claim")
SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9₹"“(])')


class Verdict(BaseModel):
    id: int = Field(description="The sentence number")
    label: Literal["supported", "partial", "unsupported", "uncited_claim", "not_a_claim"]
    reason: str = Field(description="One short sentence explaining the verdict")


class SectionVerdicts(BaseModel):
    verdicts: list[Verdict]


VERIFY_PROMPT = """You are a strict fact-checker.
Below are numbered sentences from one section of a report, and the source excerpts they cite.
Give EVERY sentence exactly one label:
- supported: every factual claim in the sentence is stated in the cited excerpts
- partial: some of it is supported, but part goes beyond the sources (extra detail, stronger wording, or an inferred cause)
- unsupported: the cited excerpts do not support it
- uncited_claim: states a specific fact but has no citation
- not_a_claim: not a factual claim (for example it says the sources lack data, or it is a transition)
Judge ONLY from the excerpts given. Add a one-sentence reason for each.

Sources:
{excerpts}

Sentences:
{sentences}
"""


# ---------- plain-Python helpers (no LLM) ----------

def split_sections(report: str) -> list[tuple[str, str]]:
    """Return [(heading, text)] for every checkable section of the report."""
    body = report.split("\n## Sources")[0]
    parts = re.split(r"^## ", body, flags=re.MULTILINE)
    sections = []
    for part in parts[1:]:
        heading, _, text = part.partition("\n")
        if heading.strip().lower() in SKIP_SECTIONS:
            continue
        sections.append((heading.strip(), text.strip()))
    return sections


def split_sentences(text: str) -> list[str]:
    flat = " ".join(text.split())
    return [s.strip() for s in SENTENCE_SPLIT.split(flat) if len(s.split()) >= 4]


def cited_ids(sentence: str) -> list[int]:
    ids: list[int] = []
    for match in CITATION.finditer(sentence):
        for num in match.group(1).split(","):
            i = int(num.strip())
            if i not in ids:
                ids.append(i)
    return ids


def build_summary(counts: dict, flagged: list[tuple[str, str, str]]) -> str:
    factual = sum(counts[k] for k in FACTUAL)
    if factual == 0:
        return "## Automated Verification\n\nNo factual sentences could be checked.\n"

    strict = counts["supported"] / factual * 100
    lenient = (counts["supported"] + counts["partial"]) / factual * 100
    lines = [
        "## Automated Verification",
        "",
        f"Checked {factual} factual sentences against their cited sources: "
        f"{counts['supported']} supported, {counts['partial']} partly supported, "
        f"{counts['unsupported']} unsupported, {counts['uncited_claim']} without a citation.",
        "",
        f"Support rate: **{strict:.0f}%** fully supported, **{lenient:.0f}%** fully or partly supported.",
    ]
    if counts["unchecked"]:
        lines += ["", f"{counts['unchecked']} sentence(s) could not be checked (a verification call failed)."]
    if flagged:
        lines += ["", "Flagged sentences:"]
        for label, sentence, reason in flagged:
            short = sentence if len(sentence) <= 170 else sentence[:167] + "..."
            lines.append(f"- ({label}) \"{short}\" - {reason}")
    lines += [
        "",
        "_This check is done by an LLM and can itself be wrong. Treat flags as pointers for manual review._",
        "",
    ]
    return "\n".join(lines)


# ---------- LLM step ----------

def check_section(sentences: list[str], sources: list[dict]) -> dict[int, Verdict]:
    needed = sorted({i for s in sentences for i in cited_ids(s)})
    excerpts = "\n\n".join(
        f"[{i}] {sources[i - 1]['title']}\n{sources[i - 1].get('text', '')}"
        for i in needed
        if 1 <= i <= len(sources)
    ) or "(no sources cited)"
    numbered = "\n".join(f"{n}. {s}" for n, s in enumerate(sentences, 1))

    result = get_structured_llm(SectionVerdicts, role="smart").invoke(
        VERIFY_PROMPT.format(excerpts=excerpts, sentences=numbered)
    )
    return {v.id: v for v in result.verdicts}


def verify_node(state: ResearchState) -> dict:
    report = state["final_report"]
    sources = state.get("sources", [])

    counts = {k: 0 for k in (*FACTUAL, "not_a_claim", "unchecked")}
    flagged: list[tuple[str, str, str]] = []

    for heading, text in split_sections(report):
        sentences = split_sentences(text)
        if not sentences:
            continue
        print(f"  verifying: {heading[:70]}")
        try:
            verdicts = check_section(sentences, sources)
        except Exception as e:
            print(f"  [verification failed for this section: {type(e).__name__}]")
            verdicts = {}

        for n, sentence in enumerate(sentences, 1):
            verdict = verdicts.get(n)
            if verdict is None:
                counts["unchecked"] += 1
                continue
            counts[verdict.label] += 1
            if verdict.label in ("partial", "unsupported", "uncited_claim"):
                flagged.append((verdict.label, sentence, verdict.reason))

    summary = build_summary(counts, flagged)
    return {
        "final_report": report.rstrip() + "\n\n" + summary,
        "verification": counts,
    }