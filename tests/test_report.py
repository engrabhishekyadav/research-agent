import types

import report

NEGATIVE = (
    "The findings do not contain information on the technical challenges households face [10]. "
    "The review paper discusses grid integration, but it does not detail household-level issues [10]. "
    "The sources do not mention challenges faced by households [11]. "
    "No source cites specific grid-integration issues such as voltage problems [10, 11]."
)
POSITIVE = (
    "The upfront cost of a 5 kW system is between 4 and 6 lakh rupees before subsidy [6]. "
    "After the subsidy the cost drops to roughly 1.8 to 2.2 lakh rupees [7]. "
    "The levelized cost of energy is about Rs 2.5 per unit [7]. "
    "The sources do not give a figure for maintenance costs [7]."
)


def _src(url):
    return [{"title": "S", "url": url, "text": "t"}]


def test_mostly_negative_finding_is_detected():
    assert report._mostly_negative(NEGATIVE)


def test_one_caveat_among_facts_is_kept():
    assert not report._mostly_negative(POSITIVE)
    assert not report._mostly_negative("Costs are listed in the findings [1]. The sources do not specify payback [1].")


def test_is_usable_needs_sources_and_citations():
    assert not report._is_usable({"summary": "Fact [1].", "sources": []})
    assert not report._is_usable({"summary": "A fact without any marker.", "sources": _src("http://a.com")})
    assert not report._is_usable({"summary": NEGATIVE, "sources": _src("http://a.com")})
    assert report._is_usable({"summary": POSITIVE, "sources": _src("http://a.com")})


def _run(monkeypatch, findings, followups=None):
    captured = {}

    class FakeLLM:
        def invoke(self, prompt):
            captured["prompt"] = prompt
            return types.SimpleNamespace(content="## Executive Summary\nBody [1].")

    monkeypatch.setattr(report, "get_llm", lambda role="smart", temperature=0.0: FakeLLM())
    out = report.write_report_node({"topic": "T", "findings": findings, "followups": followups or {}})
    prompt = captured.get("prompt", "")
    body = prompt.split("Findings:")[1].split("Unanswered:")[0] if prompt else ""
    unanswered = prompt.split("Unanswered:")[1] if prompt else ""
    return out, body, unanswered, captured


def test_unusable_findings_go_to_limitations_not_the_body(monkeypatch):
    findings = [
        {"question": "Good question", "summary": "Fact one is stated clearly here [1].", "sources": _src("http://a.com")},
        {"question": "Uncited question", "summary": "Claims without any marker at all.", "sources": _src("http://b.com")},
        {"question": "Empty question", "summary": "No usable sources found.", "sources": []},
        {"question": "Negative question", "summary": NEGATIVE, "sources": _src("http://c.com")},
    ]
    out, body, unanswered, _ = _run(monkeypatch, findings)
    assert "Good question" in body
    for name in ("Uncited question", "Empty question", "Negative question"):
        assert name not in body
        assert name in unanswered
    assert [s["url"] for s in out["sources"]] == ["http://a.com"]


def test_followup_is_linked_to_its_parent(monkeypatch):
    findings = [
        {"question": "Q-costs", "summary": "Costs are listed in detail here [1].", "sources": _src("http://a.com")},
        {"question": "Q-payback", "summary": "Payback is about four years [1].", "sources": _src("http://b.com")},
        {"question": "Q-states", "summary": "Nothing found.", "sources": []},
        {"question": "Q-states-2", "summary": "Gujarat leads in installations [1].", "sources": _src("http://c.com")},
    ]
    followups = {"Q-payback": "Q-costs", "Q-states-2": "Q-states"}
    _, body, unanswered, _ = _run(monkeypatch, findings, followups)
    assert 'FOLLOW-UP to the finding: "Q-costs"' in body          # parent answered: merge note
    assert 'FOLLOW-UP to the finding: "Q-states"' not in body     # parent had no facts: no note
    assert "Q-states" not in unanswered.replace("Q-states-2", "")  # covered by its follow-up


def test_nothing_usable_returns_a_short_report_without_calling_the_llm(monkeypatch):
    findings = [{"question": "Q", "summary": "No usable sources found.", "sources": []}]
    out, _, _, captured = _run(monkeypatch, findings)
    assert "No usable sources" in out["final_report"]
    assert "prompt" not in captured