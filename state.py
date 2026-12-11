"""
state.py - The shared memory of the graph.

Every node reads from this state and returns a PARTIAL update.
`findings` has a REDUCER (operator.add): results from parallel researchers
are APPENDED to one list instead of overwriting each other.
"""
import operator
from typing import Annotated, TypedDict


class ResearchState(TypedDict, total=False):
    topic: str                                     # what the user wants researched
    sub_questions: list[str]                       # produced by the plan node
    findings: Annotated[list[dict], operator.add]  # appended by researchers
    gaps: list[str]                                # follow-up questions from reflect
    followups: dict[str, str]                      # follow-up question -> the earlier question it refines
    iteration_count: int                           # reflection rounds done so far
    final_report: str                              # produced by write_report, extended by verify
    sources: list[dict]                            # global source list (with text) for verification
    verification: dict                             # sentence counts per verdict