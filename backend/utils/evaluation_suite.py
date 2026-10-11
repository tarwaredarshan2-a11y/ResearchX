from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
import re
from pathlib import Path

from .hybrid_retriever import weighted_rrf
from .retriever import BM25Retriever, DenseRetriever


@dataclass
class QueryLabel:
    query: str
    relevant_chunk_ids: set[str]


def precision_at_k(results: list, relevant: set[str], k: int = 5) -> float:
    if not results:
        return 0.0
    retrieved = [result.chunk_id for result in results[:k]]
    return len(set(retrieved) & relevant) / k


def recall_at_k(results: list, relevant: set[str], k: int = 5) -> float:
    if not relevant:
        return 0.0
    retrieved = [result.chunk_id for result in results[:k]]
    return len(set(retrieved) & relevant) / len(relevant)


def mrr(results: list, relevant: set[str]) -> float:
    for index, result in enumerate(results, start=1):
        if result.chunk_id in relevant:
            return 1.0 / index
    return 0.0


def evaluate_retrieval(dense: DenseRetriever, bm25: BM25Retriever, labels: list[QueryLabel]) -> dict:
    if not labels:
        return {"message": "No evaluation data available."}
    metrics = {"Dense Retrieval": [], "BM25": [], "Dense + BM25 + RRF": []}
    for label in labels:
        dense_results = dense.search(label.query, top_k=5)
        sparse_results = bm25.search(label.query, top_k=5)
        hybrid_results = weighted_rrf(dense_results, sparse_results, top_k=5)
        for name, results in [
            ("Dense Retrieval", dense_results),
            ("BM25", sparse_results),
            ("Dense + BM25 + RRF", hybrid_results),
        ]:
            metrics[name].append(
                {
                    "Precision@5": precision_at_k(results, label.relevant_chunk_ids),
                    "Recall@5": recall_at_k(results, label.relevant_chunk_ids),
                    "MRR": mrr(results, label.relevant_chunk_ids),
                }
            )
    return {name: average_metric(rows) for name, rows in metrics.items()}


def load_evaluation_cases(path: str | Path) -> list[dict]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not load evaluation cases from '{path}': {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Evaluation cases must use schema_version 1.")
    cases = payload.get("cases")
    if not isinstance(cases, list):
        raise ValueError("Evaluation cases must contain a list in the 'cases' field.")
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ValueError(f"Evaluation case {index} must be an object.")
        if not isinstance(case.get("id"), str) or not case["id"].strip():
            raise ValueError(f"Evaluation case {index} requires a non-empty string id.")
        if not isinstance(case.get("query"), str) or not case["query"].strip():
            raise ValueError(f"Evaluation case '{case['id']}' requires a non-empty query.")
        chunk_ids = case.get("relevant_chunk_ids")
        if not isinstance(chunk_ids, list) or not all(isinstance(item, str) for item in chunk_ids):
            raise ValueError(f"Evaluation case '{case['id']}' requires relevant_chunk_ids as a string list.")
    return cases


def evaluate_labeled_retrieval(
    dense: DenseRetriever,
    bm25: BM25Retriever,
    cases: list[dict],
) -> dict:
    if not cases:
        return {"message": "No evaluation data available.", "case_count": 0}
    labels = [
        QueryLabel(case["query"], set(case["relevant_chunk_ids"]))
        for case in cases
    ]
    return {"case_count": len(labels), "retrieval": evaluate_retrieval(dense, bm25, labels)}


def average_metric(rows: list[dict]) -> dict:
    keys = rows[0].keys()
    return {key: sum(row[key] for row in rows) / len(rows) for key in keys}


def rrf_ablation(dense_results: list, sparse_results: list) -> dict:
    experiments = [(1.0, 0.0), (0.75, 0.25), (0.65, 0.35), (0.5, 0.5), (0.25, 0.75), (0.0, 1.0)]
    return {
        f"{dense_weight:.2f}/{sparse_weight:.2f}": [
            result.chunk_id for result in weighted_rrf(dense_results, sparse_results, dense_weight, sparse_weight)
        ]
        for dense_weight, sparse_weight in experiments
    }


def chunk_ablation_settings() -> list[dict]:
    return [
        {"chunk_size": 600, "overlap": 100},
        {"chunk_size": 900, "overlap": 150},
        {"chunk_size": 1200, "overlap": 200},
    ]


def evaluate_matrix_extraction(predictions: list[dict], gold: list[dict]) -> dict:
    predicted_by_id = {str(row.get("paper_id", "")): row for row in predictions}
    totals = {"field_value_correct": 0, "field_total": 0, "quote_correct": 0, "quote_total": 0, "page_correct": 0, "page_total": 0}
    for gold_row in gold:
        prediction = predicted_by_id.get(str(gold_row.get("paper_id", "")), {})
        predicted_sources = prediction.get("field_evidence", {})
        for field, expected in gold_row.get("fields", {}).items():
            if not isinstance(expected, dict):
                continue
            expected_value = normalize_label(str(expected.get("value", "")))
            if not expected_value:
                continue
            totals["field_total"] += 1
            actual_value = normalize_label(str(prediction.get(field, "")))
            totals["field_value_correct"] += actual_value == expected_value
            expected_quote = normalize_label(str(expected.get("quote", "")))
            expected_page = expected.get("page")
            source = predicted_sources.get(field) or {}
            if expected_quote:
                totals["quote_total"] += 1
                actual_quote = normalize_label(str(source.get("quote", "")))
                totals["quote_correct"] += actual_quote == expected_quote
            if expected_page is not None:
                totals["page_total"] += 1
                totals["page_correct"] += source.get("page") == expected_page
    return {
        "field_value_accuracy": safe_ratio(totals["field_value_correct"], totals["field_total"]),
        "quotation_exact_match": safe_ratio(totals["quote_correct"], totals["quote_total"]),
        "page_reference_accuracy": safe_ratio(totals["page_correct"], totals["page_total"]),
        "counts": totals,
    }


def evaluate_claim_support(predictions: list[dict], gold: list[dict]) -> dict:
    gold_by_id = {str(item.get("id", "")): bool(item.get("supported")) for item in gold}
    pairs = [
        (bool(prediction.get("supported")), gold_by_id[str(prediction.get("id", ""))])
        for prediction in predictions
        if str(prediction.get("id", "")) in gold_by_id
    ]
    true_positive = sum(actual and expected for actual, expected in pairs)
    false_positive = sum(actual and not expected for actual, expected in pairs)
    false_negative = sum(not actual and expected for actual, expected in pairs)
    correct = sum(actual == expected for actual, expected in pairs)
    return {
        "accuracy": safe_ratio(correct, len(pairs)),
        "precision": safe_ratio(true_positive, true_positive + false_positive),
        "recall": safe_ratio(true_positive, true_positive + false_negative),
        "counts": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "total": len(pairs),
        },
    }


def normalize_label(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def safe_ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate labeled ResearchX retrieval cases.")
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path("data/benchmarks/evaluation_cases.json"),
        help="Path to the manually annotated evaluation case JSON.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional path where measured retrieval metrics should be saved as JSON.",
    )
    args = parser.parse_args()
    cases = load_evaluation_cases(args.cases)
    if not cases:
        print(json.dumps({"message": "No evaluation data available.", "case_count": 0}, indent=2))
        return

    dense = DenseRetriever()
    bm25 = BM25Retriever(dense.load_all_records())
    results = evaluate_labeled_retrieval(dense, bm25, cases)
    rendered = json.dumps(results, indent=2)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
