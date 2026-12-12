import types

import reflect
import research


# ---------------------------------------------------------------- research
class ScriptedLLM:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = 0

    def invoke(self, prompt):
        self.calls += 1
        return types.SimpleNamespace(content=self.outputs.pop(0))


def _prepare(monkeypatch, outputs, search_results=None):
    llm = ScriptedLLM(outputs)
    results = search_results if search_results is not None else [
        {"title": "Gov", "url": "https://pib.gov.in/a", "snippet": "x" * 200},
        {"title": "Blog", "url": "https://blog.example.com/b", "snippet": "y" * 200},
    ]
    monkeypatch.setattr(research, "get_llm", lambda role="smart", temperature=0.0: llm)
    monkeypatch.setattr(research, "search_web", lambda q, max_results=8: results)
    monkeypatch.setattr(research, "fetch_page", lambda url: "")
    return llm


def _finding(out):
    return out["findings"][0]


def test_dangling_sentences_are_dropped():
    drop = research._drop_dangling
    assert drop("Panels come with a performance warranty of about [7].") == ""
    assert drop("Costs fell to roughly [1, 2].") == ""
    assert drop("The subsidy is capped at 78,000 rupees [2].") != ""
    assert drop("The scheme is run by the Ministry of New and Renewable Energy [3].") != ""


def test_cited_summary_uses_one_llm_call(monkeypatch):
    llm = _prepare(monkeypatch, ["Fact A is stated [1]. Fact B is stated [2]."])
    out = research.research_node({"question": "Q?"})
    assert llm.calls == 1
    assert _finding(out)["summary"].startswith("Fact A")
    assert len(_finding(out)["sources"]) == 2


def test_uncited_summary_is_asked_again(monkeypatch):
    llm = _prepare(monkeypatch, ["Fact A. Fact B.", "Fact A is stated [1]."])
    out = research.research_node({"question": "Q?"})
    assert llm.calls == 2
    assert "[1]" in _finding(out)["summary"]


def test_summary_that_never_gets_citations_becomes_unanswered(monkeypatch):
    llm = _prepare(monkeypatch, ["Fact A. Fact B.", "Still no markers here."])
    out = research.research_node({"question": "Q?"})
    assert llm.calls == 2
    assert _finding(out)["sources"] == []


def test_dangling_sentence_is_removed_from_the_finding(monkeypatch):
    _prepare(monkeypatch, ["Net metering lets homeowners export power [1]. The warranty is about [1]. The cap is 78,000 rupees [1]."])
    out = research.research_node({"question": "Q?"})
    summary = _finding(out)["summary"]
    assert "warranty" not in summary
    assert "78,000" in summary


def test_empty_search_triggers_a_query_rewrite(monkeypatch):
    llm = _prepare(monkeypatch, ["short query", "Fact A is stated [1]."])
    calls = {"n": 0}
    good = [{"title": "Gov", "url": "https://pib.gov.in/a", "snippet": "x" * 200}]

    def search(q, max_results=8):
        calls["n"] += 1
        return [] if calls["n"] == 1 else good

    monkeypatch.setattr(research, "search_web", search)
    out = research.research_node({"question": "A very long research question about many things?"})
    assert calls["n"] == 2
    assert llm.calls == 2
    assert len(_finding(out)["sources"]) == 1


def test_no_search_results_gives_an_empty_finding(monkeypatch):
    _prepare(monkeypatch, ["same query"], search_results=[])
    out = research.research_node({"question": "same query"})
    assert _finding(out)["sources"] == []


# ---------------------------------------------------------------- reflect
FINDINGS = [
    {"question": "Q-costs", "summary": "Costs [1]. Payback not specified."},
    {"question": "Q-states", "summary": "No state data."},
]


def _reflect_with(monkeypatch, result):
    seen = {}

    class Fake:
        def invoke(self, prompt):
            seen["prompt"] = prompt
            return result

    monkeypatch.setattr(reflect, "get_structured_llm", lambda schema, role="smart": Fake())
    return seen


def test_reflect_links_followups_to_their_parent(monkeypatch):
    result = types.SimpleNamespace(is_sufficient=False, gaps=["Payback period?", "State statistics?", "Third?"], parents=[1])
    seen = _reflect_with(monkeypatch, result)
    out = reflect.reflect_node({"topic": "T", "findings": FINDINGS, "iteration_count": 0})
    assert out["gaps"] == ["Payback period?", "State statistics?"]          # capped at 2
    assert out["followups"] == {"Payback period?": "Q-costs"}              # missing parent number means no link
    assert out["iteration_count"] == 1
    assert "[1] Q: Q-costs" in seen["prompt"] and "[2] Q: Q-states" in seen["prompt"]


def test_reflect_ignores_an_out_of_range_parent(monkeypatch):
    result = types.SimpleNamespace(is_sufficient=False, gaps=["G1"], parents=[99])
    _reflect_with(monkeypatch, result)
    assert reflect.reflect_node({"topic": "T", "findings": FINDINGS, "iteration_count": 0})["followups"] == {}


def test_reflect_sufficient_means_no_gaps(monkeypatch):
    result = types.SimpleNamespace(is_sufficient=True, gaps=["ignored"], parents=[1])
    _reflect_with(monkeypatch, result)
    assert reflect.reflect_node({"topic": "T", "findings": FINDINGS, "iteration_count": 0})["gaps"] == []


def test_reflect_stops_at_the_round_limit(monkeypatch):
    seen = _reflect_with(monkeypatch, None)
    out = reflect.reflect_node({"topic": "T", "findings": FINDINGS, "iteration_count": reflect.MAX_REFLECTIONS})
    assert out == {"gaps": []}
    assert "prompt" not in seen            # no LLM call once the limit is reached


def test_router_sends_researchers_or_goes_to_the_report():
    sends = reflect.route_after_reflect({"gaps": ["A?", "B?"]})
    assert [s.node for s in sends] == ["research", "research"]
    assert [s.arg for s in sends] == [{"question": "A?"}, {"question": "B?"}]
    assert reflect.route_after_reflect({"gaps": []}) == "write_report"