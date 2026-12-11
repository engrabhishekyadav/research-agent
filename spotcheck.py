"""
spotcheck.py - Pick random sentences from reports so YOU can check them by hand.

Usage:
    python spotcheck.py eval_reports/baseline_02.md
    python spotcheck.py eval_reports/baseline_01.md eval_reports/baseline_02.md --n 5

For every report it picks --n random cited sentences (about half of them contain
numbers or dates, because that is where mistakes hide), prints them with the URLs
they cite, and appends them to spotcheck_sheet.csv. Open that file in Excel and
fill in the last two columns (your_label, your_note) while you check each one.
"""
import argparse
import csv
import os
import random
import re

CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9₹"“(])')
SKIP_SECTIONS = {"limitations", "sources", "automated verification"}
OUT_CSV = "spotcheck_sheet.csv"
FIELDS = ["report", "sentence", "cited_sources", "your_label", "your_note"]


def parse_report(text: str):
    """Return (sources, sentences). sources = {number: (title, url)}."""
    sources: dict[int, tuple[str, str]] = {}
    body = text
    if "\n## Sources" in text:
        body, rest = text.split("\n## Sources", 1)
        for line in rest.split("\n## ")[0].splitlines():
            m = re.match(r"\[(\d+)\]\s+(.*?)\s+-\s+(https?://\S+)\s*$", line.strip())
            if m:
                sources[int(m.group(1))] = (m.group(2), m.group(3))

    sentences = []
    for part in re.split(r"^## ", body, flags=re.MULTILINE)[1:]:
        heading, _, section = part.partition("\n")
        if heading.strip().lower() in SKIP_SECTIONS:
            continue
        for s in SENTENCE_SPLIT.split(" ".join(section.split())):
            s = s.strip()
            if len(s.split()) >= 6 and CITATION.search(s):
                sentences.append(s)
    return sources, sentences


def cited_numbers(sentence: str) -> list[int]:
    nums: list[int] = []
    for m in CITATION.finditer(sentence):
        for n in m.group(1).split(","):
            if int(n) not in nums:
                nums.append(int(n))
    return nums


def pick(sentences: list[str], n: int, rng: random.Random) -> list[str]:
    numeric = [s for s in sentences if re.search(r"\d", CITATION.sub("", s))]
    other = [s for s in sentences if s not in numeric]
    rng.shuffle(numeric)
    rng.shuffle(other)
    half = (n + 1) // 2
    chosen = numeric[:half]
    chosen += other[: n - len(chosen)]
    if len(chosen) < n:
        chosen += numeric[half:][: n - len(chosen)]
    return chosen


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+", help="report .md files")
    parser.add_argument("--n", type=int, default=5, help="sentences per report")
    parser.add_argument("--seed", type=int, default=None, help="fix the randomness")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    new_file = not os.path.exists(OUT_CSV)
    with open(OUT_CSV, "a", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()

        for path in args.files:
            with open(path, encoding="utf-8") as f:
                sources, sentences = parse_report(f.read())
            print("\n" + "=" * 72)
            print(f"{path}  ({len(sentences)} cited sentences available)")
            print("=" * 72)

            for i, sentence in enumerate(pick(sentences, args.n, rng), 1):
                urls = []
                for num in cited_numbers(sentence):
                    title, url = sources.get(num, ("?", "(source not found)"))
                    urls.append(f"[{num}] {url}")
                print(f"\n#{i}  {sentence}")
                for u in urls:
                    print(f"     open: {u}")
                writer.writerow({
                    "report": os.path.basename(path),
                    "sentence": sentence,
                    "cited_sources": " | ".join(urls),
                    "your_label": "",
                    "your_note": "",
                })

    print(f"\nSaved to {OUT_CSV}. Open it in Excel and fill 'your_label' and 'your_note'.")


if __name__ == "__main__":
    main()