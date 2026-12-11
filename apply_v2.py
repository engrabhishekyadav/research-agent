"""
apply_v2.py - Prompt changes for the "v2" experiment.

Run ONCE, and only AFTER you have finished your baseline runs:
    python apply_v2.py

It edits research.py (summarizer prompt) and report.py (writer prompt) to
stop invented causes, keep hedge words, and keep dates/numbers attached to
the right thing. It does NOT touch verify.py, so the measuring instrument
stays the same and baseline vs v2 stays comparable.
"""


def patch(path: str, old: str, new: str, marker: str) -> None:
    text = open(path, encoding="utf-8").read()
    if marker in text:
        print(f"{path}: already patched")
        return
    assert old in text, f"{path}: patch target not found - did you edit this prompt?"
    open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
    print(f"{path}: patched")


patch(
    "research.py",
    "- After each fact, cite the source number like [1] or [2].\n",
    "- After each fact, cite the source number like [1] or [2].\n"
    "- Do NOT add causes, effects or explanations that the sources do not state. "
    "Keep hedging words (may, potentially, expected, estimated) exactly as the source uses them.\n"
    "- Attach each date and number only to the thing the source attaches it to. "
    "If you are not sure, leave it out.\n",
    marker="Do NOT add causes, effects",
)

patch(
    "report.py",
    "- Only claim what a finding's sources actually support. Do not generalise beyond them.\n",
    "- Only claim what a finding's sources actually support. Do not generalise beyond them.\n"
    "- Do NOT add causal words (because, resulted in, led to, directly, consequently, which encouraged) "
    "unless the finding itself states that link. Keep hedges like 'may' or 'potentially': "
    "never turn a possibility into a fact, including in the Executive Summary.\n",
    marker="Do NOT add causal words",
)