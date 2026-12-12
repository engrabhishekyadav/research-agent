import types

import verify

REPORT = """# Topic

## Executive Summary
GST 2.0 simplified the slabs into three rates [1]. Small firms gained liquidity from faster refunds [2, 3]. Costs will fall a lot soon.

## How did rates change?
The council met in September 2025 and approved the new slabs [1]. The sources do not quantify the effect on small firms.

## Limitations
This section is skipped even though it has enough words [1].

## Sources

[1] A - http://a.com
"""
SOURCES = [
    {"title": "A", "url": "http://a.com", "text": "slabs 5 18 40"},
    {"title": "B", "url": "http://b.com", "text": "refunds"},
    {"title": "C", "url": "http://c.com", "text": "liquidity"},
]


def test_split_sections_skips_limitations_and_sources():
    assert [h for h, _ in verify.split_sections(REPORT)] == ["Executive Summary", "How did rates change?"]


def test_split_sentences_drops_tiny_fragments():
    text = "Short one. This sentence is long enough to count. Another long enough sentence here."
    assert verify.split_sentences(text) == [
        "This sentence is long enough to count.",
        "Another long enough sentence here.",
    ]


def test_cited_ids_keeps_order_without_duplicates():
    assert verify.cited_ids("Gained liquidity [2, 3]. Also [1] and [2].") == [2, 3, 1]


def test_build_summary_percentages():
    counts = {"supported": 2, "partial": 2, "unsupported": 1, "uncited_claim": 0, "not_a_claim": 0, "unchecked": 0}
    text = verify.build_summary(counts, [("partial", "A sentence.", "because")])
    assert "**40%**" in text and "**80%**" in text
    assert "(partial)" in text


def test_build_summary_with_nothing_to_check():
    counts = {k: 0 for k in ("supported", "partial", "unsupported", "uncited_claim", "not_a_claim", "unchecked")}
    assert "No factual sentences" in verify.build_summary(counts, [])


def test_verify_node_counts_and_appends_summary(monkeypatch):
    import re

    class FakeLLM:
        def invoke(self, prompt):
            part = prompt.split("Sentences:")[1]
            ids = [int(m) for m in re.findall(r"^(\d+)\. ", part, flags=re.MULTILINE)]
            labels = ["supported", "partial", "unsupported", "uncited_claim", "not_a_claim"]
            return types.SimpleNamespace(verdicts=[
                types.SimpleNamespace(id=i, label=labels[(i - 1) % 5], reason="fake reason") for i in ids
            ])

    monkeypatch.setattr(verify, "get_structured_llm", lambda schema, role="smart": FakeLLM())
    out = verify.verify_node({"final_report": REPORT, "sources": SOURCES})

    assert out["verification"]["supported"] == 2
    assert out["verification"]["partial"] == 2
    assert out["verification"]["unsupported"] == 1
    assert out["final_report"].startswith("# Topic")
    assert "## Automated Verification" in out["final_report"]
    assert "(unsupported)" in out["final_report"]


def test_a_failed_section_counts_as_unchecked(monkeypatch):
    class Broken:
        def invoke(self, prompt):
            raise RuntimeError("provider down")

    monkeypatch.setattr(verify, "get_structured_llm", lambda schema, role="smart": Broken())
    out = verify.verify_node({"final_report": REPORT, "sources": SOURCES})
    assert out["verification"]["unchecked"] == 5