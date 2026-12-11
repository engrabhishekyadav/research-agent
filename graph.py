"""
graph.py - Wire the nodes together.

START -> plan -> [approve_plan] -> research x N (parallel) -> reflect -+-> gaps? -> research x M -> reflect ...
                                                                       +-> ok?   -> write_report -> verify -> END

build_graph() with no arguments gives the plain graph (what eval.py uses).
  checkpointer=...       saves state after every step, so a run can be resumed
  require_approval=True  adds the approve_plan node (needs a checkpointer)
"""
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from approve import approve_plan_node
from nodes import plan_node
from reflect import reflect_node, route_after_reflect
from report import write_report_node
from research import research_node
from state import ResearchState
from verify import verify_node


def dispatch(state: ResearchState):
    return [Send("research", {"question": q}) for q in state["sub_questions"]]


def build_graph(checkpointer=None, require_approval: bool = False):
    builder = StateGraph(ResearchState)

    builder.add_node("plan", plan_node)
    builder.add_node("research", research_node)
    builder.add_node("reflect", reflect_node)
    builder.add_node("write_report", write_report_node)
    builder.add_node("verify", verify_node)

    builder.add_edge(START, "plan")
    if require_approval:
        builder.add_node("approve_plan", approve_plan_node)
        builder.add_edge("plan", "approve_plan")
        builder.add_conditional_edges("approve_plan", dispatch)
    else:
        builder.add_conditional_edges("plan", dispatch)

    builder.add_edge("research", "reflect")
    builder.add_conditional_edges("reflect", route_after_reflect)
    builder.add_edge("write_report", "verify")
    builder.add_edge("verify", END)

    return builder.compile(checkpointer=checkpointer)