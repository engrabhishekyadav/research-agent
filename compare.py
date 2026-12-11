"""
compare.py - Compare two versions of the agent, topic by topic.

Usage:
    python compare.py --a baseline --b v2

Why paired? Both versions ran on the SAME topics, so we compare each topic with
itself. That removes the topic-to-topic differences (some topics are just harder)
and leaves only the effect of the change.

The 95% interval is a rough one (mean difference +/- t * standard error).
If the interval includes 0, the data do NOT show a clear difference.
"""
import argparse
import csv
import math
import statistics

RESULTS_CSV = "eval_results.csv"
COLS = [
    "strict_support_pct", "lenient_support_pct", "high_authority_pct",
    "sources", "unanswered_questions", "llm_requests", "seconds",
]
# two-sided 95% t values by degrees of freedom
T95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26,
       10: 2.23, 11: 2.20, 12: 2.18, 13: 2.16, 14: 2.14, 15: 2.13, 16: 2.12, 17: 2.11,
       18: 2.10, 19: 2.09, 20: 2.09}


def load(label: str) -> dict[str, dict]:
    """Successful rows for one label, keyed by topic (last row wins)."""
    rows = {}
    with open(RESULTS_CSV, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            if r["label"] == label and not r["error"]:
                rows[r["topic"]] = r
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", default="baseline")
    parser.add_argument("--b", default="v2")
    args = parser.parse_args()

    a, b = load(args.a), load(args.b)
    topics = [t for t in a if t in b]
    print(f"{args.a}: {len(a)} runs | {args.b}: {len(b)} runs | topics in both: {len(topics)}\n")
    if len(topics) < 3:
        print("Need at least 3 shared topics to compare.")
        return

    print(f"strict_support_pct per topic ({args.a} -> {args.b}):")
    for t in topics:
        x, y = a[t]["strict_support_pct"], b[t]["strict_support_pct"]
        if x != "" and y != "":
            print(f"  {t[:48]:48s} {float(x):6.1f} -> {float(y):6.1f}   ({float(y) - float(x):+.1f})")

    print(f"\n{'metric':24s} {'mean diff':>10s} {'95% interval':>22s}   verdict")
    for col in COLS:
        diffs = [float(b[t][col]) - float(a[t][col])
                 for t in topics if a[t][col] != "" and b[t][col] != ""]
        n = len(diffs)
        if n < 3:
            continue
        mean = statistics.mean(diffs)
        se = statistics.stdev(diffs) / math.sqrt(n)
        margin = T95.get(n - 1, 2.0) * se
        lo, hi = mean - margin, mean + margin
        verdict = "no clear difference" if lo <= 0 <= hi else ("B higher" if mean > 0 else "B lower")
        print(f"{col:24s} {mean:+10.1f} {f'[{lo:+.1f}, {hi:+.1f}]':>22s}   {verdict}")

    print("\nA positive difference means the second label is higher. Higher is better for support,")
    print("authority and sources; LOWER is better for unanswered_questions, llm_requests and seconds.")


if __name__ == "__main__":
    main()
