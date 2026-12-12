import approve
import plan_review
import runs
import tools


# ---------------------------------------------------------------- runs table
def test_runs_table_add_update_list():
    conn = runs.connect(":memory:")
    runs.add_run(conn, "aaa11111", "First topic")
    runs.add_run(conn, "bbb22222", "Second topic")
    runs.set_status(conn, "aaa11111", "done")
    rows = runs.list_runs(conn)
    assert rows[0][0] == "bbb22222"                       # newest first
    assert {r[0]: r[2] for r in rows} == {"aaa11111": "done", "bbb22222": "unfinished"}


# ---------------------------------------------------------------- plan review screen
def _review(questions, answers):
    it = iter(answers)
    return plan_review.review_plan(questions, input_fn=lambda prompt: next(it))


def test_review_delete_edit_add_then_approve():
    result = _review(["A", "B", "C", "D"], ["d 2", "e 1", "New first", "a", "Extra", "x", ""])
    assert result == ["New first", "C", "D", "Extra"]


def test_review_cannot_approve_an_empty_plan():
    assert _review(["A", "B"], ["d 1,2", "", "a", "Only one", ""]) == ["Only one"]


def test_review_respects_the_question_limit():
    questions = [f"Q{i}" for i in range(approve.MAX_QUESTIONS)]
    assert _review(questions, ["a", ""]) == questions


# ---------------------------------------------------------------- approve node
def test_approve_node_uses_the_edited_list(monkeypatch):
    state = {"sub_questions": ["A", "B", "C"]}
    monkeypatch.setattr(approve, "interrupt", lambda payload: ["X ", "", "Y"])
    assert approve.approve_plan_node(state)["sub_questions"] == ["X", "Y"]


def test_approve_node_keeps_the_plan_on_any_other_answer(monkeypatch):
    state = {"sub_questions": ["A", "B"]}
    for answer in ("approve", [], None):
        monkeypatch.setattr(approve, "interrupt", lambda payload, a=answer: a)
        assert approve.approve_plan_node(state)["sub_questions"] == ["A", "B"]


def test_approve_node_caps_the_number_of_questions(monkeypatch):
    monkeypatch.setattr(approve, "interrupt", lambda payload: [f"q{i}" for i in range(20)])
    assert len(approve.approve_plan_node({"sub_questions": ["A"]})["sub_questions"]) == approve.MAX_QUESTIONS


# ---------------------------------------------------------------- source ranking
def test_source_scores():
    assert tools.source_score("https://static.pib.gov.in/doc.pdf") == 2
    assert tools.source_score("https://www.reuters.com/a") == 2
    assert tools.source_score("https://random-blog.example.com/x") == 1
    assert tools.source_score("https://www.linkedin.com/pulse/x") == 0
    assert tools.source_score("https://notreuters.com/x") == 1        # look-alike domain gets no boost


def test_rank_results_puts_authority_first_and_removes_nothing():
    results = [
        {"title": "L", "url": "https://linkedin.com/y", "snippet": ""},
        {"title": "B", "url": "https://blog.example.com/z", "snippet": ""},
        {"title": "P", "url": "https://pib.gov.in/x", "snippet": ""},
    ]
    ranked = tools.rank_results(results)
    assert [r["title"] for r in ranked] == ["P", "B", "L"]
    assert len(ranked) == 3


# ---------------------------------------------------------------- search retries
def test_search_retries_and_then_succeeds(monkeypatch):
    calls = {"n": 0}

    class FakeDDGS:
        def text(self, query, max_results=5):
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("rate limited")
            return [{"title": "T", "href": "http://x.com", "body": "B"}]

    monkeypatch.setattr(tools, "DDGS", FakeDDGS)
    monkeypatch.setattr(tools.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(tools, "MIN_SECONDS_BETWEEN_SEARCHES", 0)
    assert tools.search_web("test") == [{"title": "T", "url": "http://x.com", "snippet": "B"}]
    assert calls["n"] == 3


def test_search_gives_up_quietly_after_three_failures(monkeypatch):
    class AlwaysFails:
        def text(self, query, max_results=5):
            raise RuntimeError("blocked")

    monkeypatch.setattr(tools, "DDGS", AlwaysFails)
    monkeypatch.setattr(tools.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(tools, "MIN_SECONDS_BETWEEN_SEARCHES", 0)
    assert tools.search_web("test") == []


def test_fetch_page_never_raises(monkeypatch):
    def boom(url):
        raise RuntimeError("network down")

    monkeypatch.setattr(tools.trafilatura, "fetch_url", boom)
    assert tools.fetch_page("http://example.com") == ""