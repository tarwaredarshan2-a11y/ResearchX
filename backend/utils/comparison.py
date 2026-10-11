from __future__ import annotations

import re

from .evidence import EvidenceRecord
from .retriever import tokenize


FIELDS = ["method", "model", "dataset", "metric", "result", "limitation"]


def extract_structured_facts(passage: str) -> dict:
    lower = passage.lower()
    facts = {field: "Not reported" for field in FIELDS}
    if any(word in lower for word in ["method", "approach", "framework", "algorithm"]):
        facts["method"] = sentence_with(passage, ["method", "approach", "framework", "algorithm"])
    if any(word in lower for word in ["model", "cnn", "rnn", "lstm", "bert", "transformer", "svm"]):
        facts["model"] = sentence_with(passage, ["model", "cnn", "rnn", "lstm", "bert", "transformer", "svm"])
    if any(word in lower for word in ["dataset", "data set", "benchmark", "corpus"]):
        facts["dataset"] = sentence_with(passage, ["dataset", "data set", "benchmark", "corpus"])
    if any(word in lower for word in ["accuracy", "precision", "recall", "f1", "auc", "metric"]):
        facts["metric"] = sentence_with(passage, ["accuracy", "precision", "recall", "f1", "auc", "metric"])
    if any(word in lower for word in ["achieved", "outperform", "improved", "result", "%"]):
        facts["result"] = sentence_with(passage, ["achieved", "outperform", "improved", "result", "%"])
    if any(word in lower for word in ["limitation", "limited", "future work", "challenge", "however"]):
        facts["limitation"] = sentence_with(passage, ["limitation", "limited", "future work", "challenge", "however"])
    return facts


def sentence_with(text: str, needles: list[str]) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    for sentence in sentences:
        lower = sentence.lower()
        if any(needle in lower for needle in needles):
            return sentence[:260]
    return "Not reported"


def compare_papers(evidence_records: list[EvidenceRecord]) -> list[dict]:
    rows_by_paper: dict[str, dict] = {}
    for record in evidence_records:
        row = rows_by_paper.setdefault(
            record.paper,
            {
                "Paper": record.paper,
                "Method": "Not reported",
                "Dataset": "Not reported",
                "Metric": "Not reported",
                "Finding": "Not reported",
                "Limitation": "Not reported",
            },
        )
        facts = extract_structured_facts(record.passage)
        if row["Method"] == "Not reported" and facts["method"] != "Not reported":
            row["Method"] = facts["method"]
        if row["Dataset"] == "Not reported" and facts["dataset"] != "Not reported":
            row["Dataset"] = facts["dataset"]
        if row["Metric"] == "Not reported" and facts["metric"] != "Not reported":
            row["Metric"] = facts["metric"]
        if row["Finding"] == "Not reported" and facts["result"] != "Not reported":
            row["Finding"] = facts["result"]
        if row["Limitation"] == "Not reported" and facts["limitation"] != "Not reported":
            row["Limitation"] = facts["limitation"]
    return list(rows_by_paper.values())


def analyze_disagreements(evidence_records: list[EvidenceRecord]) -> list[dict]:
    rows = []
    passages_by_paper: dict[str, list[EvidenceRecord]] = {}
    for record in evidence_records:
        passages_by_paper.setdefault(record.paper, []).append(record)
    papers = list(passages_by_paper)
    for left_index, left in enumerate(papers):
        for right in papers[left_index + 1 :]:
            left_records = passages_by_paper[left]
            right_records = passages_by_paper[right]
            left_text = " ".join(record.passage for record in left_records).lower()
            right_text = " ".join(record.passage for record in right_records).lower()
            left_metrics = {metric for metric in ("accuracy", "precision", "recall", "f1", "auc") if metric in left_text}
            right_metrics = {metric for metric in ("accuracy", "precision", "recall", "f1", "auc") if metric in right_text}
            shared_metrics = left_metrics & right_metrics
            category = "No contradiction identified"
            reason = "No direct conflict was established by the heuristic; inspect both source passages."
            if shared_metrics and bool(set(("not", "failed", "lower", "worse", "decreased")) & set(tokenize(left_text))) != bool(set(("not", "failed", "lower", "worse", "decreased")) & set(tokenize(right_text))):
                category = "Potential conflict — human review required"
                reason = f"The passages discuss {', '.join(sorted(shared_metrics))} and may differ in direction; compare the original studies."
            elif left_metrics != right_metrics:
                category = "Different reported metrics"
                reason = "The passages mention different evaluation metrics; this is not evidence of conflicting results."
            rows.append({
                "Paper A": left,
                "Paper B": right,
                "Category": category,
                "Reason": reason,
                "evidence": [
                    {"paper": record.paper, "page": record.page, "passage": record.passage}
                    for record in (left_records[:2] + right_records[:2])
                ],
                "Review Status": "AI Suggested",
            })
    return rows
