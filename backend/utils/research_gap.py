from __future__ import annotations

from collections import defaultdict

from .evidence import EvidenceRecord


GAP_STATEMENT_CUES = (
    "limitation",
    "limited",
    "future work",
    "future research",
    "further work",
    "future direction",
    "future study",
    "underexplored",
    "lack",
    "small dataset",
    "challenge",
    "not evaluated",
)
EXPLICIT_GAP_CUES = (
    "future work",
    "future research",
    "future study",
    "further work",
    "underexplored",
    "research gap",
    "remains unexplored",
    "has not been studied",
)


def detect_candidate_gaps(evidence_records: list[EvidenceRecord]) -> list[dict]:
    candidates: dict[str, dict] = {}
    for record in evidence_records:
        for statement in extract_gap_statements(record.passage):
            title = classify_gap_title(statement.lower())
            gap = candidates.setdefault(
                title,
                {
                    "title": title,
                    "description": "A candidate research challenge supported by the statements below; it is not a novelty claim.",
                    "why_it_appears": "The source passages explicitly mention a limitation or future-work direction.",
                    "supporting_papers": set(),
                    "supporting_pages": defaultdict(set),
                    "evidence": [],
                    "confidence": "Medium",
                    "review_status": "AI Suggested",
                    "novelty_claim": False,
                    "_has_explicit_statement": False,
                },
            )
            gap["supporting_papers"].add(record.paper)
            gap["supporting_pages"][record.paper].add(record.page)
            explicit_statement = any(cue in statement.lower() for cue in EXPLICIT_GAP_CUES)
            gap["_has_explicit_statement"] |= explicit_statement
            evidence_item = {
                "paper": record.paper,
                "page": record.page,
                "passage": statement,
                "statement_type": "Explicitly stated" if explicit_statement else "Limitation statement",
            }
            if evidence_item not in gap["evidence"]:
                gap["evidence"].append(evidence_item)

    formatted = []
    for gap in candidates.values():
        paper_count = len(gap["supporting_papers"])
        gap["confidence"] = "High" if paper_count >= 3 else "Medium" if paper_count >= 2 else "Low"
        gap["gap_type"] = "Explicitly stated" if gap.pop("_has_explicit_statement") else "Inferred"
        if gap["gap_type"] == "Inferred":
            gap["why_it_appears"] = "The candidate is inferred from reported limitations; it is not explicitly stated as a future-work direction and is not a novelty claim."
        gap["supporting_papers"] = sorted(gap["supporting_papers"])
        gap["supporting_pages"] = {
            paper: sorted(pages) for paper, pages in sorted(gap["supporting_pages"].items(), key=lambda item: item[0])
        }
        formatted.append(gap)
    return formatted


def extract_gap_statements(text: str) -> list[str]:
    statements = []
    for sentence in text.replace("\n", " ").split(". "):
        clean = sentence.strip()
        if clean and any(cue in clean.lower() for cue in GAP_STATEMENT_CUES):
            if clean[-1] not in ".!?":
                clean += "."
            statements.append(clean)
    return statements


def classify_gap_title(text: str) -> str:
    if "dataset" in text or "data set" in text:
        return "Limited evaluation across datasets"
    if "general" in text or "real-world" in text:
        return "Limited real-world generalization evidence"
    if "metric" in text or "accuracy" in text or "f1" in text:
        return "Narrow evaluation metrics"
    return "Underexplored limitation reported in literature"
