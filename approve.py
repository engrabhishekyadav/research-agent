"""
approve.py - Human-in-the-loop: pause the graph and wait for a person.

interrupt(...) stops the graph right here and saves everything to the checkpoint.
Later, the program resumes it with Command(resume=<value>), and that value becomes
the return value of interrupt(...).

IMPORTANT: when the graph resumes, this node runs AGAIN from its first line.
So nothing before interrupt() may have side effects (no API calls, no writes).
"""
from langgraph.types import interrupt

from state import ResearchState

MAX_QUESTIONS = 6   # protects your free quota even if the user adds many


def approve_plan_node(state: ResearchState) -> dict:
    decision = interrupt({
        "message": "Approve or edit the sub-questions before research starts",
        "sub_questions": state["sub_questions"],
    })

    # decision is the edited list of questions (or anything else = keep the plan)
    if isinstance(decision, list):
        cleaned = [q.strip() for q in decision if isinstance(q, str) and q.strip()]
        if cleaned:
            return {"sub_questions": cleaned[:MAX_QUESTIONS]}
    return {"sub_questions": state["sub_questions"]}