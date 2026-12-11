"""
citations.py - Merge the findings from all researchers into one report input.

Every researcher numbers ITS OWN sources [1], [2]. When findings are combined,
"[1]" would mean different websites. We renumber citations globally by URL and
build one clean source list in plain Python, so it can never be hallucinated.
Handles both [1] and grouped citations like [1, 2].
"""
import re

CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def merge_findings(findings: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Returns (renumbered_findings, sources)
      renumbered_findings: [{'question', 'summary'}] with global [n] citations
      sources: [{'title', 'url'}] in citation order; only sources actually cited
    """
    url_to_id: dict[str, int] = {}
    sources: list[dict] = []
    renumbered: list[dict] = []

    for f in findings:
        local = {i: s for i, s in enumerate(f.get("sources", []), 1)}

        def replace(match: re.Match) -> str:
            ids = []
            for num in match.group(1).split(","):
                src = local.get(int(num.strip()))
                if src is None:
                    continue  # citation to a source that does not exist: drop it
                if src["url"] not in url_to_id:
                    url_to_id[src["url"]] = len(url_to_id) + 1
                    sources.append(src)
                gid = url_to_id[src["url"]]
                if gid not in ids:
                    ids.append(gid)
            return f"[{', '.join(map(str, ids))}]" if ids else ""

        summary = CITATION.sub(replace, f["summary"])
        renumbered.append({"question": f["question"], "summary": summary})

    return renumbered, sources