"""
reflect.py - The agent checks its own work.

reflect_node: reads all findings and decides if they cover the topic.
              For every gap it also records WHICH earlier finding the gap follows up,
              so the report writer can merge the two instead of contradicting itself.
route_after_reflect: a ROUTER. Gaps found -> send researchers again.
                     No gaps (or limit reached) -> go write the report.
"""
from langgraph.types import Send
from pydantic import BaseModel, Field

from llm import get_structured_llm
from state import ResearchState

MAX_REFLECTIONS = 1   # extra research rounds allowed (protects free quota)
MAX_GAPS = 2          # follow-up questions per round


class Reflection(BaseModel):
    is_sufficient: bool = Field(
        description="True only if the findings cover the topic well enough for a useful report"
    )
    gaps: list[str] = Field(
        default_factory=list,
        description="Up to 2 specific, search-ready questions that fill the biggest gaps. Empty if sufficient.",
    )
    parents: list[int] = Field(
        default_factory=list,
        description=(
            "Same length and order as gaps. For each gap: the number of the earlier finding it "
            "follows up (the number in square brackets), or 0 if it covers a new topic."
        ),
    )


REFLECT_PROMPT = """You are a strict research reviewer.

Topic: {topic}

Findings so far (each has a number in square brackets):
{findings}

Decide if these findings cover the topic well enough for a useful report.
Treat as a GAP:
- a finding that says no usable sources were found, or that the sources do not answer the question
- an important part of the topic that no finding addresses
- a finding whose answer drifts away from the question it was meant to answer
Reply is_sufficient=true only if there are no important gaps.
If not sufficient, write at most {max_gaps} specific, search-ready follow-up questions
that are different from the questions already researched.
If a question failed to find sources, do NOT repeat it: propose a narrower, differently-worded version that targets a specific document, scheme, or statistic.
For each follow-up, also give in parents the number of the earlier finding it follows up, or 0 if it covers something new."""


def reflect_node(state: ResearchState) -> dict:
    rounds = state.get("iteration_count", 0)

    if rounds >= MAX_REFLECTIONS:
        print("  reflect: round limit reached, moving on to the report")
        return {"gaps": []}

    findings = state.get("findings", [])
    findings_text = "\n\n".join(
        f"[{i}] Q: {f['question']}\nA: {f['summary']}" for i, f in enumerate(findings, 1)
    )
    result = get_structured_llm(Reflection, role="smart").invoke(
        REFLECT_PROMPT.format(
            topic=state["topic"], findings=findings_text, max_gaps=MAX_GAPS
        )
    )

    gaps = [] if result.is_sufficient else result.gaps[:MAX_GAPS]
    parents = (list(result.parents) + [0] * len(gaps))[: len(gaps)]

    followups = {}
    for gap, parent in zip(gaps, parents):
        if isinstance(parent, int) and 1 <= parent <= len(findings):
            followups[gap] = findings[parent - 1]["question"]

    print(f"  reflect: {'findings look sufficient' if not gaps else f'{len(gaps)} gap(s) found'}")
    return {"gaps": gaps, "followups": followups, "iteration_count": rounds + 1}


def route_after_reflect(state: ResearchState):
    gaps = state.get("gaps", [])
    if gaps:
        return [Send("research", {"question": q}) for q in gaps]
    return "write_report"