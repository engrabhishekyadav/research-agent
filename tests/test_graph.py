"""
Tests that run the REAL LangGraph graph with fake LLMs and a fake web.
They need the real libraries, so they skip themselves when conftest had to stub any.
"""
import os
import re
import types

import pytest

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("STUBBED_LIBS")), reason="needs the real langgraph/pydantic libraries"
)

REPORT_TEXT = (
    "## Executive Summary\n"
    "The first fact is clearly stated in the cited source [1]. The second fact is clearly stated in another source [2].\n\n"
    "## Findings\n"
    "The first section describes the main result in the cited source [1]. "
    "The second section describes a further result in another source [2].\n\n"
    "## Limitations\nNothing important is missing.\n"
)


def _install_fakes(monkeypatch):
    import nodes
    import reflect
    import report
    import research
    import verify

    class FakeText:
        def invoke(self, prompt):
            if "Rewrite this research question" in prompt:
                return types.SimpleNamespace(content="short query")
            if "You are a research assistant" in prompt:
                return types.SimpleNamespace(content="Fact one is stated here [1]. Fact two is stated there [2].")
            if "You are a research report writer" in prompt:
                return types.SimpleNamespace(content=REPORT_TEXT)
            raise AssertionError("unexpected prompt: " + prompt[:60])

    class FakeStructured:
        def __init__(self, schema):
            self.schema = schema

        def invoke(self, prompt):
            name = self.schema.__name__
            if name == "Plan":
                return self.schema(sub_questions=["Question one?", "Question two?"])
            if name == "Reflection":
                return self.schema(is_sufficient=True, gaps=[], parents=[])
            if name == "SectionVerdicts":
                part = prompt.split("Sentences:")[1]
                ids = [int(m) for m in re.findall(r"^(\d+)\. ", part, flags=re.MULTILINE)]
                return self.schema(verdicts=[verify.Verdict(id=i, label="supported", reason="ok") for i in ids])
            raise AssertionError("unexpected schema: " + name)

    fake_text = lambda role="smart", temperature=0.0: FakeText()
    fake_structured = lambda schema, role="smart", temperature=0.0: FakeStructured(schema)
    monkeypatch.setattr(nodes, "get_structured_llm", fake_structured)
    monkeypatch.setattr(reflect, "get_structured_llm", fake_structured)
    monkeypatch.setattr(verify, "get_structured_llm", fake_structured)
    monkeypatch.setattr(research, "get_llm", fake_text)
    monkeypatch.setattr(report, "get_llm", fake_text)
    monkeypatch.setattr(research, "search_web", lambda q, max_results=8: [
        {"title": "Government page", "url": "https://pib.gov.in/x", "snippet": "s" * 200},
        {"title": "Some blog", "url": "https://blog.example.com/y", "snippet": "s" * 200},
    ])
    monkeypatch.setattr(research, "fetch_page", lambda url: "page text " * 30)


def test_graph_has_the_expected_nodes():
    from graph import build_graph

    names = set(build_graph(require_approval=True).get_graph().nodes)
    assert {"plan", "approve_plan", "research", "reflect", "write_report", "verify"} <= names


def test_full_run_without_approval(monkeypatch):
    _install_fakes(monkeypatch)
    from graph import build_graph

    state = build_graph().invoke({"topic": "Test topic"})
    assert len(state["findings"]) == 2                      # two researchers ran in parallel
    assert "## Sources" in state["final_report"]
    assert "## Automated Verification" in state["final_report"]
    assert state["verification"]["supported"] >= 2


def test_pause_for_approval_then_resume_with_edited_plan(monkeypatch):
    _install_fakes(monkeypatch)
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command

    from graph import build_graph

    app = build_graph(checkpointer=MemorySaver(), require_approval=True)
    config = {"configurable": {"thread_id": "test-thread"}}

    app.invoke({"topic": "Test topic"}, config=config)
    paused = app.get_state(config)
    assert paused.next == ("approve_plan",)
    assert paused.values["sub_questions"] == ["Question one?", "Question two?"]

    app.invoke(Command(resume=["Edited question?"]), config=config)
    finished = app.get_state(config)
    assert finished.next == ()
    assert [f["question"] for f in finished.values["findings"]] == ["Edited question?"]
    assert "## Sources" in finished.values["final_report"]