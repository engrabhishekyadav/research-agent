"""
eval.py - Run the agent on several topics and record measurable results.

Usage (run a few topics per sitting to protect your free quota):
    python eval.py --label baseline --limit 3
    python eval.py --label baseline --limit 3      <- continues with the next topics
    python eval.py --label v2 --limit 3            <- after you change the agent

Each run adds one row to eval_results.csv and saves its report in eval_reports/.
Already finished (label, topic) pairs are skipped, so you can stop and resume.
"""
import argparse
import csv
import os
import statistics
import threading
import time
from collections import defaultdict

from langchain_core.callbacks import BaseCallbackHandler

import llm
from tools import source_score

TOPICS = [
    "Impact of GST changes on small businesses in India",
    "How are small startups using AI agents in India",
    "Effects of remote work on employee productivity",
    "Current state of electric vehicle adoption in India",
    "Benefits and risks of intermittent fasting",
    "How does UPI affect small merchants in India",
    "Impact of generative AI on software developer jobs",
    "Rooftop solar adoption for households in India",
    "Effects of social media use on teenage mental health",
    "Challenges facing the Indian startup funding ecosystem",
]

RESULTS_CSV = "eval_results.csv"
REPORT_DIR = "eval_reports"
FIELDS = [
    "label", "topic", "seconds", "llm_requests", "sources",
    "high_authority_pct", "low_authority_pct", "unanswered_questions",
    "reflection_rounds", "factual_sentences", "supported", "partial",
    "unsupported", "uncited", "strict_support_pct", "lenient_support_pct", "error",
]
SUMMARY_COLS = [
    "seconds", "llm_requests", "sources", "high_authority_pct", "low_authority_pct",
    "unanswered_questions", "factual_sentences", "strict_support_pct", "lenient_support_pct",
]


# ---- count every LLM request (including fallback attempts) ----
class CallCounter(BaseCallbackHandler):
    def __init__(self):
        self.n = 0
        self._lock = threading.Lock()

    def on_chat_model_start(self, serialized, messages, **kwargs):
        with self._lock:
            self.n += 1


COUNTER = CallCounter()
_original_build_models = llm._build_models


def _counted_build_models(role="smart", temperature=0.0):
    models = _original_build_models(role, temperature)
    for m in models:
        m.callbacks = [COUNTER]
    return models


llm._build_models = _counted_build_models

from graph import build_graph  # noqa: E402  (must be imported after the patch above)


def measure(state: dict, seconds: float, llm_requests: int) -> dict:
    sources = state.get("sources", [])
    scores = [source_score(s["url"]) for s in sources]
    v = state.get("verification", {})
    factual = sum(v.get(k, 0) for k in ("supported", "partial", "unsupported", "uncited_claim"))
    findings = state.get("findings", [])

    def pct(part, whole):
        return round(100 * part / whole, 1) if whole else ""

    return {
        "seconds": round(seconds),
        "llm_requests": llm_requests,
        "sources": len(sources),
        "high_authority_pct": pct(sum(1 for s in scores if s == 2), len(scores)),
        "low_authority_pct": pct(sum(1 for s in scores if s == 0), len(scores)),
        "unanswered_questions": sum(1 for f in findings if not f.get("sources")),
        "reflection_rounds": state.get("iteration_count", 0),
        "factual_sentences": factual,
        "supported": v.get("supported", 0),
        "partial": v.get("partial", 0),
        "unsupported": v.get("unsupported", 0),
        "uncited": v.get("uncited_claim", 0),
        "strict_support_pct": pct(v.get("supported", 0), factual),
        "lenient_support_pct": pct(v.get("supported", 0) + v.get("partial", 0), factual),
        "error": "",
    }


def load_rows() -> list[dict]:
    if not os.path.exists(RESULTS_CSV):
        return []
    with open(RESULTS_CSV, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def append_row(row: dict) -> None:
    new_file = not os.path.exists(RESULTS_CSV)
    with open(RESULTS_CSV, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in FIELDS})


def print_summary() -> None:
    rows = load_rows()
    if not rows:
        return
    by_label = defaultdict(list)
    failed = defaultdict(int)
    for r in rows:
        if r["error"]:
            failed[r["label"]] += 1
        else:
            by_label[r["label"]].append(r)

    print("\n" + "=" * 70)
    for label, rs in by_label.items():
        print(f"label: {label}   ({len(rs)} successful runs, {failed[label]} failed)")
        for col in SUMMARY_COLS:
            vals = [float(r[col]) for r in rs if r[col] not in ("", None)]
            if vals:
                print(f"  {col:24s} mean {statistics.mean(vals):7.1f}   min {min(vals):7.1f}   max {max(vals):7.1f}")
        print()
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="baseline", help="name of this version of the agent")
    parser.add_argument("--limit", type=int, default=3, help="max topics to run now")
    parser.add_argument("--pause", type=int, default=20, help="seconds to wait between runs")
    args = parser.parse_args()

    os.makedirs(REPORT_DIR, exist_ok=True)
    done = {(r["label"], r["topic"]) for r in load_rows() if not r["error"]}
    todo = [(i, t) for i, t in enumerate(TOPICS, 1) if (args.label, t) not in done][: args.limit]

    if not todo:
        print("Nothing left to run for this label.")
        print_summary()
        return

    app = build_graph()
    for n, (index, topic) in enumerate(todo, 1):
        print(f"\n[{n}/{len(todo)}] {topic}")
        COUNTER.n = 0
        start = time.time()
        row = {"label": args.label, "topic": topic}
        try:
            state = app.invoke({"topic": topic}, config={"max_concurrency": 2})
            row.update(measure(state, time.time() - start, COUNTER.n))
            with open(os.path.join(REPORT_DIR, f"{args.label}_{index:02d}.md"), "w", encoding="utf-8") as fh:
                fh.write(state.get("final_report", ""))
            print(f"  done: {row['strict_support_pct']}% strict support, "
                  f"{row['sources']} sources, {row['llm_requests']} LLM requests, {row['seconds']}s")
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {str(e)[:120]}"
            print(f"  FAILED: {row['error']}")
        append_row(row)
        if n < len(todo):
            time.sleep(args.pause)

    print_summary()


if __name__ == "__main__":
    main()