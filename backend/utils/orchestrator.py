from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from ..config import STATE_FILE, TOP_K
from .claim_verifier import verify_answer_claims
from .comparison import analyze_disagreements, compare_papers
from .evidence import EvidenceRecord, make_evidence_records
from .hybrid_retriever import HybridRetriever
from .literature_review import build_literature_matrix, build_traceable_matrix
from .llm import LLMClient
from .pdf_loader import Paper, extract_pdf, save_uploaded_pdf
from .research_gap import detect_candidate_gaps
from .retriever import BM25Retriever, DenseRetriever


class ResearchOrchestrator:
    def __init__(self):
        self.state = load_state()
        self.dense = DenseRetriever()
        self.bm25 = BM25Retriever(self.dense.load_all_records())
        self.hybrid = HybridRetriever(self.dense, self.bm25)
        self.llm = LLMClient()

    def process_uploads(self, uploaded_files) -> list[Paper]:
        existing_hashes = {paper["paper_id"] for paper in self.state.get("papers", [])}
        processed: list[Paper] = []
        for uploaded in uploaded_files:
            saved, _ = save_uploaded_pdf(uploaded, existing_hashes)
            if saved.status == "Duplicate":
                processed.append(saved)
                continue
            if saved.status == "Failed":
                processed.append(saved)
                continue
            paper, chunks = extract_pdf(saved.path, saved.paper_id, saved.name)
            processed.append(paper)
            if paper.status == "Processed":
                self.dense.add_chunks(chunks)
                for existing in self.state["papers"]:
                    if existing["paper_id"] == paper.paper_id:
                        break
                else:
                    self.state["papers"].append(paper.__dict__)
                existing_hashes.add(paper.paper_id)
        self.bm25 = BM25Retriever(self.dense.load_all_records())
        self.hybrid = HybridRetriever(self.dense, self.bm25)
        save_state(self.state)
        return processed

    def delete_paper(self, paper_id: str) -> bool:
        paper_to_delete = None
        for paper in self.state.get("papers", []):
            if paper.get("paper_id") == paper_id:
                paper_to_delete = paper
                break
        if not paper_to_delete:
            return False

        # 1. Delete chunks from Vector DB
        self.dense.delete_paper_chunks(paper_id)

        # 2. Delete source file from uploads/ if it exists
        if paper_to_delete.get("path"):
            file_path = Path(paper_to_delete["path"])
            if file_path.is_file():
                try:
                    file_path.unlink()
                except Exception:
                    pass

        # 3. Remove paper record from state
        self.state["papers"] = [p for p in self.state["papers"] if p.get("paper_id") != paper_id]

        # 4. Re-index retrievers
        self.bm25 = BM25Retriever(self.dense.load_all_records())
        self.hybrid = HybridRetriever(self.dense, self.bm25)

        # 5. Reset last analysis so lingering output from deleted files disappears
        self.state["last_analysis"] = {}

        save_state(self.state)
        return True

    def clear_analysis(self) -> None:
        self.state["last_analysis"] = {}
        save_state(self.state)


    def _paper_evidence(self, paper_ids: set[str] | None = None) -> list[EvidenceRecord]:
        records = []
        for item in self.dense.load_all_records():
            metadata = item.get("metadata") or {}
            paper_id = str(metadata.get("paper_id", ""))
            if paper_ids is not None and paper_id not in paper_ids:
                continue
            records.append(
                EvidenceRecord(
                    claim="",
                    paper=str(metadata.get("paper", "Unknown paper")),
                    page=int(metadata.get("page", 0) or 0),
                    section=str(metadata.get("section", "Unknown")),
                    passage=str(item.get("text", "")),
                )
            )
        return records


    def analyze(self, question: str, paper_ids: list[str] | None = None) -> dict[str, Any]:
        if not self.state.get("papers"):
            return {"error": "No research papers yet. Upload PDF papers to begin."}
        if not question.strip():
            return {"error": "Enter a research question."}
        if paper_ids is not None and not paper_ids:
            return {"error": "Select at least one research paper to analyze."}

        retrieval = self.hybrid.search(question, top_k=TOP_K, paper_ids=paper_ids)
        evidence = make_evidence_records(question, retrieval["hybrid"])
        answer = self._answer(question, evidence)
        answer_verifications = verify_answer_claims(answer, evidence)
        selected_ids = set(paper_ids) if paper_ids is not None else None
        corpus_evidence = self._paper_evidence(selected_ids)
        selected_papers = [
            paper for paper in self.state.get("papers", [])
            if selected_ids is None or paper.get("paper_id") in selected_ids
        ]
        comparison = compare_papers(corpus_evidence)
        disagreements = analyze_disagreements(corpus_evidence)
        _, matrix_summary = build_literature_matrix(corpus_evidence)
        matrix = build_traceable_matrix(corpus_evidence, selected_papers)
        gaps = detect_candidate_gaps(corpus_evidence)
        draft = generate_draft(question, evidence, matrix, gaps)

        self.state["last_analysis"] = {
            "question": question,
            "answer": answer,
            "evidence": [record.to_dict() for record in evidence],
            "verifications": answer_verifications,
            "comparison": comparison,
            "disagreements": disagreements,
            "matrix": matrix,
            "matrix_summary": matrix_summary,
            "gaps": gaps,
            "draft": draft,
            "paper_scope": paper_ids,
        }
        save_state(self.state)
        return self.state["last_analysis"]

    def summarize_paper(self, paper_id: str) -> dict[str, Any]:
        paper = next(
            (item for item in self.state.get("papers", []) if item.get("paper_id") == paper_id),
            None,
        )
        if paper is None:
            return {"error": "Paper was not found in the research library."}

        evidence = self._paper_evidence({paper_id})
        if not evidence:
            return {"error": "No extracted text is available for this paper."}

        context = "\n\n".join(
            f"[{item.paper}, p.{item.page}] {item.passage}"
            for item in evidence[:16]
        )
        prompt = (
            "Summarize this individual research paper using only the supplied passages. "
            "Cover the problem, approach, main reported findings, and stated limitations "
            "when available. Cite each factual statement as [paper name, p.N]. Do not infer "
            "missing details; state when the passages do not report them.\n\n"
            f"Paper: {paper.get('name', 'Untitled paper')}\n\nEvidence:\n{context}"
        )
        try:
            summary = self.llm.generate(prompt)
        except Exception:
            summary = (
                extractive_summary(evidence)
                + "\n\nLLM summary unavailable; this is an extractive summary from indexed passages."
            )
        return {
            "paper_id": paper_id,
            "name": paper.get("name", "Untitled paper"),
            "summary": summary,
            "evidence": [record.to_dict() for record in evidence[:16]],
            "verifications": verify_answer_claims(summary, evidence[:16]),
        }


    def _answer(self, question: str, evidence: list[EvidenceRecord]) -> str:
        if not evidence:
            return "Insufficient evidence found in the uploaded literature."
        context = "\n\n".join(f"[{item.paper}, p.{item.page}] {item.passage}" for item in evidence[:6])
        if self.llm.available:
            prompt = f"Research question:\n{question}\n\nRetrieved evidence:\n{context}"
            try:
                return self.llm.generate(prompt)
            except Exception as exc:
                return extractive_answer(evidence) + f"\n\nLLM note: {self.llm.provider} could not be used ({exc})."
        return extractive_answer(evidence)


def extractive_summary(evidence: list[EvidenceRecord], max_sentences: int = 6) -> str:
    lines = []
    seen = set()
    for record in evidence:
        sentences = re.split(r"(?<=[.!?])\s+", record.passage.strip())
        for sentence in sentences:
            clean = sentence.strip()
            key = clean.casefold()
            if len(clean) < 30 or key in seen:
                continue
            seen.add(key)
            lines.append(f"- {clean} [{record.paper}, p.{record.page}]")
            if len(lines) == max_sentences:
                return "\n".join(lines)
    if not lines:
        return "Insufficient evidence found in the uploaded literature."
    return "\n".join(lines)


def extractive_answer(evidence: list[EvidenceRecord]) -> str:
    lines = ["Evidence-grounded answer based on retrieved passages:"]
    for record in evidence[:5]:
        first_sentence = re.split(r"(?<=[.!?])\s+", record.passage)[0]
        lines.append(f"- {first_sentence} [{record.paper}, p.{record.page}]")
    return "\n".join(lines)


def generate_draft(question: str, evidence: list[EvidenceRecord], matrix: list[dict], gaps: list[dict]) -> str:
    if not evidence:
        return "No research draft yet.\nGenerate a draft from your analyzed literature."
    citations = {f"{record.paper}, p.{record.page}" for record in evidence}
    matrix_lines = []
    for row in matrix:
        for field, source in (row.get("field_evidence") or {}).items():
            if not source:
                continue
            citation = f"{source['paper']}, p.{source['page']}"
            citations.add(citation)
            matrix_lines.append(f"- {row['Paper']} — {field}: {source['quote']} [{citation}]")
    matrix_text = "\n".join(matrix_lines) or "- Insufficient evidence found for the selected papers."
    gap_lines = []
    for gap in gaps:
        gap_lines.append(f"- {gap['title']} ({gap['gap_type']}): {gap['description']}")
        for source in gap.get("evidence", []):
            citation = f"{source['paper']}, p.{source['page']}"
            citations.add(citation)
            gap_lines.append(f"  - {source['passage']} [{citation}]")
    gap_text = "\n".join(gap_lines) or "- No candidate research gaps were extracted from the analyzed passages."
    refs = "\n".join(f"- {citation}" for citation in sorted(citations))
    return f"""# Evidence-Supported Research Draft

## Abstract
This draft summarizes evidence retrieved for the research question: {question}. Claims are limited to uploaded literature. [RESULT TO BE INSERTED]

## Introduction
The analyzed literature is used to identify methods, findings, limitations, and candidate research gaps with page-level evidence.

## Related Work
{matrix_text}

## Methodology
ResearchX processes uploaded PDFs, chunks page-level text, retrieves evidence using dense retrieval and BM25, fuses rankings with weighted RRF, and verifies claims against retrieved passages.

## Results
[RESULT TO BE INSERTED]

## Discussion
The retrieved evidence supports cautious synthesis only. Candidate gaps should be reviewed by a human researcher before use.

## Candidate Research Gaps
{gap_text}

## Conclusion
The available evidence provides a structured starting point for literature analysis, but experimental claims require human validation and additional study.

## References
{refs}
"""


def draft_to_latex(markdown: str) -> str:
    def escape_text(text: str) -> str:
        replacements = {
            "\\": r"\textbackslash{}",
            "&": r"\&",
            "%": r"\%",
            "$": r"\$",
            "#": r"\#",
            "_": r"\_",
            "{": r"\{",
            "}": r"\}",
            "~": r"\textasciitilde{}",
            "^": r"\textasciicircum{}",
        }
        return "".join(replacements.get(character, character) for character in text)

    lines = []
    title = None
    in_list = False
    for line in markdown.splitlines():
        if line.startswith("# "):
            title = escape_text(line[2:].strip())
            continue
        if line.startswith("## "):
            if in_list:
                lines.append(r"\end{itemize}")
                in_list = False
            lines.append(f"\\section{{{escape_text(line[3:].strip())}}}")
        elif line.startswith("- "):
            if not in_list:
                lines.append(r"\begin{itemize}")
                in_list = True
            lines.append(f"\\item {escape_text(line[2:].strip())}")
        else:
            if in_list:
                lines.append(r"\end{itemize}")
                in_list = False
            if line.strip():
                lines.append(escape_text(line))
            else:
                lines.append(r"\par")
    if in_list:
        lines.append(r"\end{itemize}")

    document = ["\\documentclass[conference]{IEEEtran}", "\\begin{document}"]
    if title:
        document.extend([f"\\title{{{title}}}", r"\maketitle"])
    document.extend(lines)
    document.append(r"\end{document}")
    return "\n".join(document) + "\n"


def load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return {"papers": [], "last_analysis": {}}
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read ResearchX state file '{STATE_FILE}': {exc}") from exc
    if not isinstance(state, dict):
        raise ValueError(f"ResearchX state file '{STATE_FILE}' must contain a JSON object.")
    state.setdefault("papers", [])
    state.setdefault("last_analysis", {})
    if not isinstance(state["papers"], list) or not isinstance(state["last_analysis"], dict):
        raise ValueError(
            f"ResearchX state file '{STATE_FILE}' has invalid 'papers' or 'last_analysis' data."
        )
    return state


def save_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=STATE_FILE.parent,
            prefix=f".{STATE_FILE.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(state, temporary_file, indent=2)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, STATE_FILE)
    except OSError as exc:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise RuntimeError(f"Could not save ResearchX state file '{STATE_FILE}': {exc}") from exc
