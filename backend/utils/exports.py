from __future__ import annotations

import hashlib
import json
import re
import csv
import io
from typing import TYPE_CHECKING

from .orchestrator import save_state

if TYPE_CHECKING:
    from .orchestrator import ResearchOrchestrator


def latex_escape(text: str) -> str:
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


def review_key(kind: str, item: dict) -> str:
    raw = f"{kind}:{item.get('paper', '')}:{item.get('page', '')}:{item.get('title', item.get('passage', ''))}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def persist_review_status(
    orchestrator: ResearchOrchestrator, kind: str, item: dict, status: str
) -> None:
    key = review_key(kind, item)
    statuses = orchestrator.state.setdefault("review_statuses", {})
    statuses[key] = status
    save_state(orchestrator.state)


def add_approved_gap_to_draft(orchestrator: ResearchOrchestrator, gap: dict) -> None:
    analysis = orchestrator.state.get("last_analysis", {})
    draft = analysis.get("draft", "# Research draft\n\n## Candidate Research Gaps\n")
    title = gap.get("title", "Research Gap")
    if f"### {title}" in draft:
        return
    citations = sorted({
        f"[{evidence.get('paper')}, p.{evidence.get('page')}]"
        for evidence in gap.get("evidence", [])
        if evidence.get("paper")
    })
    block = f"\n### {title}\n{gap.get('description', '')}\nSources: {' '.join(citations)}\n"
    if "## Candidate Research Gaps" in draft:
        draft = draft.replace("## Candidate Research Gaps", f"## Candidate Research Gaps\n{block}")
    else:
        draft = f"{draft}\n\n## Candidate Research Gaps\n{block}"
    analysis["draft"] = draft
    orchestrator.state["last_analysis"] = analysis
    save_state(orchestrator.state)


def build_bibtex(papers: list[dict]) -> str:
    entries = []
    seen: dict[str, int] = {}
    for index, paper in enumerate(papers, start=1):
        raw_name = paper.get("name", f"Paper_{index}")
        clean_name = raw_name.removesuffix(".pdf")
        slug = re.sub(r"[^a-z0-9]", "_", clean_name.lower()).strip("_")
        seen[slug] = seen.get(slug, 0) + 1
        key = f"researchx_{slug}_{seen[slug]}"
        entries.append(
            f"@misc{{{key},\n"
            f"  title = {{{latex_escape(clean_name)}}},\n"
            f"  author = {{author and publication details not extracted}},\n"
            f"  note = {{Uploaded PDF source document: {latex_escape(raw_name)}}}\n"
            f"}}"
        )
    return "\n\n".join(entries)


def build_evidence_jsonld(evidence: list[dict]) -> str:
    nodes = []
    papers_seen: dict[str, str] = {}
    for index, item in enumerate(evidence, start=1):
        paper_name = item.get("paper", "Unknown Paper")
        if paper_name not in papers_seen:
            paper_id = f"urn:paper:{hashlib.sha256(paper_name.encode('utf-8')).hexdigest()[:12]}"
            papers_seen[paper_name] = paper_id
            nodes.append({"@type": "ScholarlyArticle", "@id": paper_id, "name": paper_name})
        nodes.append({
            "@type": "Quotation",
            "@id": f"urn:quote:{index}",
            "text": item.get("passage", ""),
            "pagination": str(item.get("page", 1)),
            "isPartOf": {"@id": papers_seen[paper_name]},
        })
    return json.dumps({"@context": "https://schema.org", "@graph": nodes}, indent=2)


def literature_matrix_to_latex(matrix: list[dict]) -> str:
    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{p{2.5cm}p{3.5cm}p{3cm}p{2.5cm}p{3cm}p{3cm}}",
        r"\hline",
        r"\textbf{Paper} & \textbf{Method} & \textbf{Dataset} & \textbf{Metrics} & \textbf{Key Findings} & \textbf{Limitations} \\",
        r"\hline",
    ]
    for row in matrix:
        lines.append(
            f"{latex_escape(str(row.get('Paper', '')))} & "
            f"{latex_escape(str(row.get('Method', '')))} & "
            f"{latex_escape(str(row.get('Dataset', '')))} & "
            f"{latex_escape(str(row.get('Metrics', '')))} & "
            f"{latex_escape(str(row.get('Key Findings', '')))} & "
            f"{latex_escape(str(row.get('Limitations', '')))} \\\\"
        )
    lines.extend([r"\hline", r"\end{tabular}", r"\caption{Cross-Paper Literature Matrix}", r"\end{table*}"])
    return "\n".join(lines)


def matrix_to_csv(matrix: list[dict]) -> str:
    fields = [
        "Research Problem",
        "Methodology",
        "Models or Algorithms",
        "Dataset",
        "Evaluation Metrics",
        "Reported Results",
        "Limitations",
        "Future Directions",
    ]
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Paper", "Field", "Value", "Source Paper", "Page", "Supporting Quote", "Evidence Type"])
    for row in matrix:
        for field in fields:
            evidence = row.get("field_evidence", {}).get(field) or {}
            value = row.get(field, "Not Reported")
            writer.writerow([
                row.get("Paper", ""),
                field,
                value,
                evidence.get("paper", ""),
                evidence.get("page", ""),
                evidence.get("quote", ""),
                evidence.get("evidence_type", ""),
            ])
    return output.getvalue()


def analysis_to_markdown(analysis: dict) -> str:
    lines = [
        "# ResearchX Analysis",
        "",
        f"**Question:** {analysis.get('question', '')}",
        "",
        "## Evidence-grounded answer",
        "",
        str(analysis.get("answer", "No analysis available.")),
        "",
        "## Comparative evidence matrix",
        "",
    ]
    for row in analysis.get("matrix", []):
        lines.extend([f"### {row.get('Paper', 'Untitled paper')}", ""])
        for field, value in row.items():
            if field in {"Paper", "paper_id", "field_evidence"}:
                continue
            source = (row.get("field_evidence") or {}).get(field) or {}
            lines.extend([f"**{field}:** {value}"])
            if source:
                lines.append(
                    f"> {source.get('quote', '')} "
                    f"([{source.get('paper', '')}, p.{source.get('page', '')}])"
                )
            lines.append("")
    lines.extend(["## Candidate research gaps", ""])
    for gap in analysis.get("gaps", []):
        lines.extend([
            f"### {gap.get('title', 'Candidate research gap')} — {gap.get('gap_type', 'Unclassified')}",
            "",
            str(gap.get("description", "")),
            "",
        ])
        for evidence in gap.get("evidence", []):
            lines.append(
                f"- {evidence.get('passage', '')} "
                f"[{evidence.get('paper', '')}, p.{evidence.get('page', '')}]"
            )
        lines.append("")
    lines.extend(["## Claim checks", ""])
    for item in analysis.get("verifications", []):
        lines.append(f"- **{item.get('status', 'Unverified')}:** {item.get('claim', '')}")
        if item.get("citation_missing"):
            lines.append("  - Warning: no page-level citation was found.")
        if item.get("citation_warning"):
            lines.append("  - Warning: at least one citation did not match retrieved evidence.")
        if item.get("quotation_warning"):
            lines.append("  - Warning: at least one quotation did not match retrieved evidence.")
    lines.extend(["", "## Cross-paper differences", ""])
    for item in analysis.get("disagreements", []):
        lines.append(
            f"- **{item.get('Category', 'Evidence comparison')}:** "
            f"{item.get('Paper A', '')} vs. {item.get('Paper B', '')} — {item.get('Reason', '')}"
        )
        for source in item.get("evidence", []):
            lines.append(
                f"  - {source.get('passage', '')} "
                f"[{source.get('paper', '')}, p.{source.get('page', '')}]"
            )
    lines.extend(["## Retrieved evidence", ""])
    for evidence in analysis.get("evidence", []):
        lines.append(
            f"- {evidence.get('passage', '')} "
            f"[{evidence.get('paper', '')}, p.{evidence.get('page', '')}]"
        )
    return "\n".join(lines).rstrip() + "\n"


def add_answer_to_draft(orchestrator: ResearchOrchestrator) -> None:
    analysis = orchestrator.state.get("last_analysis", {})
    answer = analysis.get("answer", "").strip()
    if not answer:
        return
    draft = analysis.get("draft", "")
    if answer not in draft:
        analysis["draft"] = f"{draft}\n\n## Related Work\n{answer}\n"
        orchestrator.state["last_analysis"] = analysis
        save_state(orchestrator.state)
