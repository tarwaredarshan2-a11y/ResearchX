import csv
import io
import json

from backend.utils.claim_verifier import verify_answer_claims
from backend.utils.comparison import analyze_disagreements
from backend.utils.evidence import EvidenceRecord
from backend.utils.evaluation_suite import (
    evaluate_claim_support,
    evaluate_labeled_retrieval,
    evaluate_matrix_extraction,
    load_evaluation_cases,
)
from backend.utils.exports import analysis_to_markdown, matrix_to_csv
from backend.utils.literature_review import build_traceable_matrix
from backend.utils.research_gap import detect_candidate_gaps


def test_matrix_fields_keep_exact_quotes_and_page_provenance():
    records = [
        EvidenceRecord(
            claim="",
            paper="Paper A",
            page=4,
            section="Methods",
            passage="The proposed framework uses a transformer model. We evaluate accuracy on the CICIDS dataset.",
        )
    ]

    matrix = build_traceable_matrix(records, [{"paper_id": "p1", "name": "Paper A"}])

    assert matrix[0]["paper_id"] == "p1"
    assert matrix[0]["Methodology"] == "The proposed framework uses a transformer model."
    assert matrix[0]["field_evidence"]["Methodology"] == {
        "paper": "Paper A",
        "page": 4,
        "quote": "The proposed framework uses a transformer model.",
        "evidence_type": "Source statement (heuristic extraction)",
    }
    assert matrix[0]["Future Directions"] == "Not Reported"


def test_gap_candidates_link_statements_and_distinguish_recurrence():
    records = [
        EvidenceRecord("", "Paper A", 3, "Discussion", "A limitation is the small dataset used for evaluation."),
        EvidenceRecord("", "Paper B", 8, "Conclusion", "Future work will evaluate additional datasets."),
    ]

    gaps = detect_candidate_gaps(records)

    assert len(gaps) == 1
    assert gaps[0]["gap_type"] == "Explicitly stated"
    assert gaps[0]["novelty_claim"] is False
    assert {item["paper"] for item in gaps[0]["evidence"]} == {"Paper A", "Paper B"}
    assert all(item["page"] in {3, 8} and item["passage"] for item in gaps[0]["evidence"])
    limitation_only = detect_candidate_gaps(records[:1])
    assert limitation_only[0]["gap_type"] == "Inferred"


def test_answer_verification_flags_missing_citations_and_unsupported_claims():
    evidence = [
        EvidenceRecord(
            claim="",
            paper="Paper A",
            page=5,
            section="Results",
            passage="The transformer achieved higher F1 performance than the baseline.",
        )
    ]

    results = verify_answer_claims(
        "The transformer achieved higher F1 performance [Paper A, p.5]. "
        "The method works for every hospital [Unknown, p.99].",
        evidence,
    )

    assert results[0]["status"] == "Supported (heuristic)"
    assert results[0]["citations"] == [{"paper": "Paper A", "page": 5, "valid": True}]
    assert results[1]["status"] == "Insufficient support (heuristic)"
    assert results[1]["citation_warning"] is True
    quotation = verify_answer_claims('The source states “transformer achieved higher F1”.', evidence)[0]
    assert quotation["quotations"] == [{"quote": "transformer achieved higher F1", "valid": True}]
    unsupported_quotation = verify_answer_claims('The source says “accuracy was 99 percent”.', evidence)[0]
    assert unsupported_quotation["quotation_warning"] is True


def test_matrix_csv_and_analysis_markdown_export_field_provenance():
    matrix = [
        {
            "Paper": "Paper A",
            "Research Problem": "Detect malware.",
            "paper_id": "p1",
            "field_evidence": {
                "Research Problem": {
                    "paper": "Paper A",
                    "page": 2,
                    "quote": "The study detects malware.",
                    "evidence_type": "Source statement",
                }
            },
        }
    ]
    csv_rows = list(csv.DictReader(io.StringIO(matrix_to_csv(matrix))))
    problem = next(row for row in csv_rows if row["Field"] == "Research Problem")
    markdown = analysis_to_markdown({
        "question": "What is studied?",
        "answer": "Evidence-based answer.",
        "matrix": matrix,
        "gaps": [],
        "evidence": [],
    })

    assert problem["Source Paper"] == "Paper A"
    assert problem["Page"] == "2"
    assert problem["Supporting Quote"] == "The study detects malware."
    assert "Evidence-based answer." in markdown
    assert "[Paper A, p.2]" in markdown


def test_evaluation_metrics_measure_matrix_provenance_and_claim_support():
    matrix_scores = evaluate_matrix_extraction(
        [{
            "paper_id": "p1",
            "Dataset": "CICIDS",
            "field_evidence": {"Dataset": {"paper": "Paper A", "page": 2, "quote": "CICIDS dataset."}},
        }],
        [{
            "paper_id": "p1",
            "fields": {"Dataset": {"value": "CICIDS", "page": 2, "quote": "CICIDS dataset."}},
        }],
    )
    claim_scores = evaluate_claim_support(
        [{"id": "c1", "supported": True}, {"id": "c2", "supported": True}],
        [{"id": "c1", "supported": True}, {"id": "c2", "supported": False}],
    )

    assert matrix_scores["field_value_accuracy"] == 1.0
    assert matrix_scores["quotation_exact_match"] == 1.0
    assert matrix_scores["page_reference_accuracy"] == 1.0
    assert claim_scores["accuracy"] == 0.5
    assert claim_scores["precision"] == 0.5
    assert claim_scores["recall"] == 1.0


def test_potential_conflicts_include_both_page_linked_passages():
    records = [
        EvidenceRecord("", "Paper A", 5, "Results", "The model achieved higher F1 performance."),
        EvidenceRecord("", "Paper B", 7, "Results", "The model did not achieve higher F1 performance."),
    ]

    result = analyze_disagreements(records)[0]

    assert result["Category"] == "Potential conflict — human review required"
    assert {(item["paper"], item["page"]) for item in result["evidence"]} == {("Paper A", 5), ("Paper B", 7)}


def test_evaluation_loader_and_runner_do_not_report_results_for_empty_labels(tmp_path):
    path = tmp_path / "evaluation_cases.json"
    path.write_text(json.dumps({"schema_version": 1, "cases": []}), encoding="utf-8")

    cases = load_evaluation_cases(path)
    result = evaluate_labeled_retrieval(None, None, cases)

    assert cases == []
    assert result == {"message": "No evaluation data available.", "case_count": 0}
