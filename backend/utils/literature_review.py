from __future__ import annotations

import re
from collections import Counter

from .comparison import compare_papers, extract_structured_facts
from .evidence import EvidenceRecord
from .retriever import tokenize


MATRIX_FIELDS = {
    "Research Problem": ("problem", "challenge", "aim", "objective", "address"),
    "Methodology": ("method", "approach", "framework", "technique", "proposed"),
    "Models or Algorithms": ("model", "algorithm", "classifier", "transformer", "network"),
    "Dataset": ("dataset", "data set", "benchmark", "corpus"),
    "Evaluation Metrics": ("accuracy", "precision", "recall", "f1", "auc", "metric"),
    "Reported Results": ("result", "achieved", "outperform", "improv", "performance", "%"),
    "Limitations": ("limitation", "limited", "constraint", "challenge", "however"),
    "Future Directions": ("future work", "future research", "future study", "future direction", "further work", "we plan"),
}


def build_traceable_matrix(
    evidence_records: list[EvidenceRecord],
    papers: list[dict],
) -> list[dict]:
    records_by_paper: dict[str, list[EvidenceRecord]] = {}
    for record in evidence_records:
        records_by_paper.setdefault(record.paper, []).append(record)

    rows = []
    for paper in papers:
        name = str(paper.get("name", "Untitled paper"))
        paper_records = records_by_paper.get(name, [])
        row: dict = {
            "Paper": name,
            "paper_id": paper.get("paper_id", ""),
            "field_evidence": {},
        }
        for field, cues in MATRIX_FIELDS.items():
            source = _field_source(paper_records, cues)
            row[field] = source["quote"] if source else "Not Reported"
            row["field_evidence"][field] = source
        rows.append(row)
    return rows


def _field_source(records: list[EvidenceRecord], cues: tuple[str, ...]) -> dict | None:
    for record in records:
        for sentence in sentence_candidates(record.passage):
            if any(cue in sentence.lower() for cue in cues):
                return {
                    "paper": record.paper,
                    "page": record.page,
                    "quote": sentence,
                    "evidence_type": "Source statement (heuristic extraction)",
                }
    return None


def sentence_candidates(text: str) -> list[str]:
    return [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", text) if sentence.strip()]


def build_literature_matrix(evidence_records: list[EvidenceRecord]) -> tuple[list[dict], dict]:
    comparison = compare_papers(evidence_records)
    matrix = []
    for row in comparison:
        matrix.append(
            {
                "Paper": row["Paper"],
                "Problem": infer_problem(evidence_records, row["Paper"]),
                "Method": row["Method"],
                "Dataset": row["Dataset"],
                "Model": infer_model(evidence_records, row["Paper"]),
                "Metrics": row["Metric"],
                "Key Findings": row["Finding"],
                "Limitations": row["Limitation"],
            }
        )

    summary = {
        "Common Approaches": common_terms(evidence_records, ["method", "approach", "model", "algorithm"]),
        "Common Findings": common_terms(evidence_records, ["achieved", "improved", "result", "performance"]),
        "Major Differences": "Compare datasets, metrics, and limitations in the matrix. Do not treat differences as contradictions without direct evidence.",
        "Common Limitations": common_terms(evidence_records, ["limited", "limitation", "future", "challenge"]),
    }
    return matrix, summary


def infer_problem(records: list[EvidenceRecord], paper: str) -> str:
    for record in records:
        if record.paper == paper and any(word in record.passage.lower() for word in ["problem", "challenge", "task"]):
            return record.passage[:260]
    return "Not reported"


def infer_model(records: list[EvidenceRecord], paper: str) -> str:
    for record in records:
        if record.paper == paper:
            facts = extract_structured_facts(record.passage)
            if facts["model"] != "Not reported":
                return facts["model"]
    return "Not reported"


def common_terms(records: list[EvidenceRecord], triggers: list[str]) -> str:
    selected = []
    for record in records:
        if any(trigger in record.passage.lower() for trigger in triggers):
            selected.extend(tokenize(record.passage))
    counts = Counter(token for token in selected if len(token) > 4)
    if not counts:
        return "Not enough evidence available."
    return ", ".join(term for term, _ in counts.most_common(6))
