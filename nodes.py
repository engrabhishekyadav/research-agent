"""
nodes.py - Each node is a plain Python function:
    takes the current state -> returns a dict of state updates.
"""
from pydantic import BaseModel, Field

from llm import get_structured_llm
from state import ResearchState

MAX_SUB_QUESTIONS = 4  # keep small: every sub-question costs free-tier quota


class Plan(BaseModel):
    """Structured output the LLM must return."""
    sub_questions: list[str] = Field(
        description="Specific, non-overlapping research sub-questions, each answerable by web search"
    )


PLAN_PROMPT = """You are a research planner.
Break the topic below into {n} specific, non-overlapping sub-questions that
together cover the topic well. Each sub-question must be answerable with a web search.

Topic: {topic}"""


def plan_node(state: ResearchState) -> dict:
    """Turn the user's topic into a list of sub-questions."""
    llm = get_structured_llm(Plan, role="smart")
    plan = llm.invoke(PLAN_PROMPT.format(n=MAX_SUB_QUESTIONS, topic=state["topic"]))
    return {
        "sub_questions": plan.sub_questions[:MAX_SUB_QUESTIONS],
        "iteration_count": 0,
    }