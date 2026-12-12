from citations import merge_findings


def _src(title, url):
    return {"title": title, "url": url}


def test_renumbers_globally_and_dedupes_by_url():
    findings = [
        {"question": "Q1", "summary": "A [1]. B [2].",
         "sources": [_src("A", "http://a.com"), _src("B", "http://b.com")]},
        {"question": "Q2", "summary": "C [1]. D [2].",
         "sources": [_src("B", "http://b.com"), _src("C", "http://c.com")]},
    ]
    merged, sources = merge_findings(findings)
    assert [m["summary"] for m in merged] == ["A [1]. B [2].", "C [2]. D [3]."]
    assert [s["url"] for s in sources] == ["http://a.com", "http://b.com", "http://c.com"]


def test_grouped_citations_are_renumbered():
    findings = [
        {"question": "Q1", "summary": "Fact [1, 2]. Again [2].",
         "sources": [_src("A", "http://a.com"), _src("B", "http://b.com")]},
        {"question": "Q2", "summary": "Other [2, 1].",
         "sources": [_src("B", "http://b.com"), _src("C", "http://c.com")]},
    ]
    merged, _ = merge_findings(findings)
    assert merged[0]["summary"] == "Fact [1, 2]. Again [2]."
    assert merged[1]["summary"] == "Other [3, 2]."


def test_citation_to_a_missing_source_is_dropped():
    findings = [{"question": "Q", "summary": "Ghost [9]. Real [1].", "sources": [_src("A", "http://a.com")]}]
    merged, sources = merge_findings(findings)
    assert "[9]" not in merged[0]["summary"]
    assert "[1]" in merged[0]["summary"]
    assert len(sources) == 1


def test_only_cited_sources_are_listed():
    findings = [{"question": "Q", "summary": "Only the second [2].",
                 "sources": [_src("A", "http://a.com"), _src("B", "http://b.com")]}]
    merged, sources = merge_findings(findings)
    assert [s["url"] for s in sources] == ["http://b.com"]
    assert merged[0]["summary"] == "Only the second [1]."