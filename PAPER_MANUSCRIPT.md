# ResearchX: An Evidence-Grounded AI Assistant for Multi-Paper Research

## Abstract

ResearchX is a local, evidence-grounded research assistant that helps students and researchers move from a collection of research-paper PDFs to traceable literature insights. Unlike a conventional PDF summarizer, it preserves paper, page, section, and chunk provenance throughout ingestion, retrieval, heuristic claim review, comparison, candidate research-gap discovery, and draft generation. The system combines dense semantic retrieval using `BAAI/bge-small-en-v1.5` with BM25 lexical retrieval and weighted Reciprocal Rank Fusion (RRF). Retrieved passages are converted into evidence records and assigned heuristic labels: **ENTAILED**, **NEUTRAL**, or **CONTRADICTED**. The application also produces a literature-review matrix, groups candidate gaps from recurring limitations, and exports a human-reviewable draft in Markdown or LaTeX. The repository includes retrieval-metric helpers but no labelled benchmark or automated benchmark importer; consequently, this paper reports the system design and a proposed evaluation protocol rather than unverified performance numbers.

**Keywords:** retrieval-augmented generation, scholarly search, hybrid retrieval, evidence provenance, claim verification, literature review, research-gap discovery

## 1. Introduction

Reviewing technical literature is difficult because relevant evidence is distributed across many papers, terminology varies between authors, and important claims are often buried in results or limitations sections. A fluent answer is not sufficient for academic work: a researcher must be able to determine which paper supports a statement, where the supporting passage appears, and whether the statement is directly supported or merely inferred.

Many document-question-answering systems optimize for answer fluency. This can hide unsupported claims, merge findings from different papers, or lose page-level provenance during summarization. ResearchX addresses this problem by treating evidence traceability as a first-class design requirement. It is intended for a student or researcher who uploads a bounded collection of papers, asks a question, inspects retrieved passages, and then decides which findings are suitable for a literature review or research proposal.

The project has four research objectives:

1. Design a multi-paper ingestion and retrieval pipeline that retains page-level provenance.
2. Combine semantic and exact-term retrieval so that both conceptual questions and technical identifiers are handled.
3. Provide conservative claim verification and explicit review states instead of presenting every generated statement as fact.
4. Assist literature synthesis and candidate research-gap discovery without claiming that an automated system can prove a gap independently.

The main contribution is an implementable workflow that connects these objectives in one maintainable application. The system does not replace scholarly judgment; it reduces the mechanical effort required to locate, compare, and review evidence.

## 2. Research Questions and Contributions

This project is structured around the following research questions:

**RQ1.** Can page-aware chunking and hybrid retrieval return evidence that is both semantically relevant and lexically faithful to a research question?

**RQ2.** Can retrieved evidence be represented in a form that makes claim verification and citation review practical for a human researcher?

**RQ3.** Can recurring limitation statements be organized into useful candidate research gaps without presenting weak evidence as a confirmed gap?

**RQ4.** Can a compact local application provide an end-to-end literature workflow while remaining transparent about missing metadata, unavailable models, and absent evaluation data?

The implementation contributes:

- A PDF-to-evidence pipeline with paper, page, section, and chunk identifiers.
- A hybrid retriever using dense embeddings, BM25, and weighted RRF.
- Evidence records with citations, confidence, verification status, and human-review status.
- Multi-paper comparison, literature-matrix generation, and limitation-oriented gap detection.
- User-facing exports for Markdown, LaTeX, and scoped BibTeX; an evidence JSON-LD helper is implemented but is not exposed as a UI download.
- Programmatic retrieval-metric and ablation helpers; no benchmark-label importer or evaluation interface is currently provided.

## 3. Related Work

ResearchX combines ideas from several established areas. Retrieval-augmented generation (RAG) uses retrieved external context to ground language-model responses rather than relying only on model parameters. Dense retrieval represents text and queries in an embedding space and is effective when the question and source passage use different wording. Sparse retrieval, including BM25, remains valuable for exact names, abbreviations, datasets, metrics, and model identifiers. Rank fusion combines complementary retrieval lists; Reciprocal Rank Fusion is particularly useful because it uses rank positions rather than requiring scores from different retrievers to be calibrated.

Sentence-transformer-style encoders provide a practical way to compare query and passage embeddings. ResearchX uses the BGE small English model as a compact default, while ChromaDB provides persistent vector storage. The system adds a provenance and review layer that is often missing from generic retrieval demos: a result is not only text, but also a citation target, confidence label, verification result, and review state.

## 4. System Requirements

The system was designed with the following functional requirements:

- Accept multiple PDF papers and reject duplicate uploads.
- Extract text page by page and preserve page and section metadata.
- Support paper-scoped analysis so users can control the literature set.
- Retrieve passages using both semantic similarity and exact lexical matching.
- Show evidence with a citation in the form `Paper, p.Page`.
- Verify claims conservatively and expose insufficient evidence as `NEUTRAL`.
- Compare methods, models, datasets, metrics, findings, and limitations.
- Identify candidate gaps from limitation-oriented passages.
- Allow AI-suggested items to be marked as human reviewed, approved, or rejected.
- Export a working draft without pretending that missing bibliographic metadata was extracted.

Non-functional requirements are transparency, local persistence, modularity, and graceful operation when the configured LLM API is unavailable. The application must not silently turn a missing model, missing benchmark, or missing citation into a success-shaped result.

## 5. Methodology

### 5.1 Document ingestion and provenance

PDF files are saved using a safe name and content hash. Duplicate hashes are detected before indexing. PyMuPDF extracts text on a page-by-page basis. Text is normalized and divided into overlapping chunks using a default chunk size of 900 characters and an overlap of 150 characters. Each chunk contains:

| Field | Purpose |
|---|---|
| `chunk_id` | Stable identifier for retrieval and deduplication |
| `paper_id` and paper name | Identifies the source document |
| `page` | Enables page-level citation |
| `section` | Provides context such as Methods or Results |
| `text` | Passage used by the retrievers |

This metadata is carried through dense retrieval, BM25 retrieval, evidence construction, claim verification, comparisons, and exports. A scanned PDF with no text layer is not treated as successfully understood; OCR is listed as future work.

### 5.2 Hybrid retrieval

The dense retriever embeds chunks with `BAAI/bge-small-en-v1.5` and stores them in a persistent ChromaDB collection. The BM25 retriever tokenizes indexed chunks and scores lexical overlap. The two ranked lists are combined using weighted RRF:

```text
RRF(d) = 0.65 / (60 + dense_rank(d))
       + 0.35 / (60 + sparse_rank(d))
```

The dense weight is 0.65, the sparse weight is 0.35, and the RRF constant is 60. These are explicit configuration values rather than hidden prompt behavior. Dense retrieval helps with paraphrases such as “generalization to unseen environments,” while BM25 helps with queries containing exact identifiers such as `CICIDS`, `F1`, or a model acronym. Results can also be restricted to selected paper IDs, preventing unrelated indexed documents from influencing a scoped analysis.

### 5.3 Evidence and claim verification

Each retrieved result becomes an evidence record containing the user claim, paper, page, section, passage, evidence type, confidence, verification status, and review status. Confidence is derived from retrieval strength and is intentionally presented as a review aid, not as a probability of truth.

The heuristic verifier assigns one of three labels:

- **ENTAILED:** lexical overlap and negation checks indicate potential support.
- **CONTRADICTED:** lexical overlap and negation checks indicate potential conflict.
- **NEUTRAL:** the heuristic did not find sufficient matching evidence.

These are screening labels, not natural-language-inference judgments or guarantees that a passage supports or contradicts a claim. The neutral state is important: absence of a retrieved supporting passage is not proof that a statement is false. Verification results remain reviewable, and users must inspect the original passage.

### 5.4 Multi-paper synthesis and gap discovery

The comparison module extracts conservative structured facts for method, model, dataset, metric, result, and limitation. Missing fields are represented as **Not reported**, which prevents the system from confusing missing extraction with a negative finding. The literature-review matrix summarizes the selected papers and flags major differences for manual inspection.

Candidate research gaps are generated from evidence containing limitation-oriented terms such as “limitation,” “future work,” “underexplored,” “small dataset,” “challenge,” or “not evaluated.” A gap records its title, explanation, supporting papers, supporting pages, passages, confidence, and review status. Confidence increases when the same limitation pattern is supported across multiple papers, but the result is explicitly labelled **Candidate Research Gap**. A human must validate whether the limitation is important, genuinely unresolved, and sufficiently novel.

### 5.5 Draft generation and export

The orchestrator retrieves evidence, creates evidence records, applies heuristic claim labels, builds the comparison matrix, detects candidate gaps, and assembles a draft. If OpenRouter or Gemini is configured, the centralized LLM wrapper can generate an answer using retrieved passages as context and an evidence-focused system instruction. If the configured provider is unavailable, ResearchX uses an extractive answer built from retrieved evidence. Neither the prompt nor the fallback guarantees that every answer is fully supported; users must verify statements and citations against the papers.

The draft can be exported as Markdown or converted to LaTeX. The interface also offers a scoped BibTeX download. An evidence JSON-LD helper exists in the code but is not exposed as a UI export. When paper author or publication metadata is not available, the BibTeX export discloses that limitation rather than fabricating bibliographic fields.

## 6. Implementation Architecture

ResearchX is implemented in Python 3.10+ with a FastAPI backend and a static HTML/CSS/JavaScript frontend. The main modules are:

| Module | Responsibility |
|---|---|
| `backend/main.py` | FastAPI routes and frontend hosting |
| `frontend/index.html`, `frontend/css/style.css`, `frontend/js/app.js` | Workspace, paper library, analysis, review, and draft interface |
| `backend/utils/pdf_loader.py` | Safe upload handling, extraction, section detection, chunking |
| `backend/utils/embeddings.py` | BGE embedding wrapper and deterministic test embedding |
| `backend/utils/retriever.py` | Dense ChromaDB and BM25 retrievers |
| `backend/utils/hybrid_retriever.py` | Weighted RRF fusion |
| `backend/utils/evidence.py` | Evidence records, citations, and confidence |
| `backend/utils/exports.py` | BibTeX, JSON-LD, and LaTeX export helpers |
| `backend/utils/claim_verifier.py` | Claim-level verdicts |
| `backend/utils/comparison.py` | Structured paper comparison |
| `backend/utils/literature_review.py` | Literature matrix synthesis |
| `backend/utils/research_gap.py` | Candidate gap detection |
| `backend/utils/evaluation_suite.py` | Retrieval metrics and ablation helpers |
| `backend/utils/orchestrator.py` | End-to-end workflow and persisted state |
| `backend/config.py` | Runtime paths, model names, weights, and status values |

The application persists uploaded files, vector data, and analysis state under `backend/`. OpenRouter or Gemini credentials are loaded from the repository-root `.env` file and are not required for the extractive fallback path.

## 7. Evaluation Protocol

No quantitative performance result should be reported until a labelled benchmark is supplied and run. The repository contains programmatic helpers that calculate Precision@5, Recall@5, and MRR for supplied query/chunk labels, compare dense, BM25, and hybrid retrieval, and enumerate RRF/chunking ablation settings. It does not load JSON/CSV labels from `data/benchmarks/`, expose an evaluation UI, or measure evidence support, claim-verification quality, gap quality, or reviewer agreement. The remaining protocol below describes proposed future evaluation.

### 7.1 Retrieval evaluation

Create a labelled set of research questions, each with a set of relevant chunk IDs. For each query, compare:

1. Dense retrieval only.
2. BM25 retrieval only.
3. Weighted hybrid retrieval.
4. Hybrid retrieval under alternative chunk sizes and overlaps.

Report Precision@5, Recall@5, and Mean Reciprocal Rank (MRR). The primary hypothesis is that hybrid retrieval will improve robustness across queries because semantic and lexical retrieval fail in different ways. This is a hypothesis to test, not a result already established by the current repository.

### 7.2 Evidence and verification evaluation

Have at least two reviewers label whether retrieved passages support a claim and whether the displayed page citation is correct. Report citation correctness rate, evidence support rate, unsupported claim rate, and inter-reviewer agreement. Evaluate the claim verifier against expert labels for ENTAILED, NEUTRAL, and CONTRADICTED. Report per-class precision, recall, and F1 rather than only aggregate accuracy, because neutral cases are expected to be common.

### 7.3 Gap-discovery evaluation

Construct a small manually reviewed set of limitation passages and candidate gaps. Measure passage-level detection precision and recall, then separately measure whether reviewers consider the grouped candidate gap useful. Use reviewer agreement to distinguish retrieval failure from disagreement about what qualifies as a research gap.

### 7.4 Ablation and reproducibility

Record model name, chunk size, overlap, top-k value, RRF weights, paper scope, and benchmark version for every run. The evaluation should include an ablation of dense weight, sparse weight, and chunking configuration. Results should be reported with the benchmark size and limitations; a small student-created benchmark should not be presented as a general performance guarantee.

## 8. Testing and Quality Controls

The repository includes unit tests for:

- Page and section metadata preservation during chunking.
- Exact-term BM25 retrieval.
- Dense/sparse RRF ordering.
- Evidence citation construction.
- Supported and unsupported claim verification.
- Candidate gap detection from limitations.
- Missing comparison fields.
- LaTeX escaping and export safety.
- Duplicate BibTeX key handling and missing metadata disclosure.
- Review-state persistence and duplicate gap insertion prevention.
- Rejection of analysis with an empty paper scope.

These tests validate core transformations and safety properties. They do not substitute for a labelled end-to-end benchmark, human evaluation, or usability study.

## 9. Discussion

The central design choice in ResearchX is to optimize for inspectability rather than maximum answer fluency. Page-level evidence lets a researcher open the source and decide whether the passage really supports the generated statement. Hybrid retrieval balances semantic similarity with exact terminology. Explicit neutral verdicts and review states reduce the risk that a plausible but weakly supported answer is accepted without inspection.

The system also separates evidence aggregation from scholarly judgement. A repeated limitation is a useful signal for investigation, but repetition alone does not establish novelty. Likewise, two papers reporting different results are not automatically contradictory: the difference may be caused by datasets, baselines, metrics, or experimental conditions. ResearchX therefore exposes differences and asks the researcher to interpret them.

The architecture is appropriate for an academic prototype because its components are replaceable. A different embedding model, NLI classifier, OCR pipeline, or metadata service can be added without rewriting the FastAPI workflow or the static frontend. The same modularity also makes the system suitable for controlled experiments on chunking, retrieval fusion, and evidence presentation.

## 10. Limitations, Ethics, and Reproducibility

The current system has several limitations:

- Scanned or image-only PDFs require OCR, which is not implemented.
- PDF extraction can lose table structure, mathematical notation, reading order, or footnote relationships.
- Claim review uses lexical overlap and negation checks; labels should not be treated as formal entailment judgments or proof.
- Candidate gaps are suggestions and require novelty checking against a broader literature search.
- The default English embedding model may perform poorly on other languages or specialized domains.
- The current repository has no labelled benchmark, so system-level accuracy is not yet known.
- LLM output quality depends on the configured OpenRouter or Gemini model and prompt context; evidence-focused instructions do not guarantee factual correctness.
- Bibliographic metadata is not reliably inferred from filenames alone.

Users should upload papers they are authorized to process and should avoid placing API keys or confidential documents in shared environments. Generated text must be reviewed before academic submission, and citations must be checked against the original paper. The application supports transparency but cannot guarantee that an uploaded paper is authentic, complete, or correctly interpreted.

For reproducibility, a study should preserve the project version, Python dependencies, embedding model, configuration values, uploaded-paper manifest, benchmark labels, and evaluation scripts. Reports should distinguish unit-test evidence from measured retrieval or human-evaluation results.

## 11. Future Work

Future development should proceed in the following order:

1. Add OCR with an explicit indicator when a page was OCR-derived.
2. Add structured PDF parsing for tables, references, headings, and two-column layouts.
3. Add a dedicated NLI model and calibrate confidence against expert labels.
4. Add benchmark import and evaluation-result visualization to the interface.
5. Extract DOI, title, authors, venue, and year from paper metadata with human correction.
6. Add multilingual and domain-specific embedding options.
7. Support stronger deduplication across versions of the same paper.
8. Add access controls and encrypted secret/document handling for multi-user deployment.

## 12. Conclusion

ResearchX is a practical evidence-grounded AI research assistant that connects document ingestion, hybrid retrieval, page-level citations, claim verification, multi-paper comparison, candidate research-gap discovery, and academic draft export. Its primary value is not that it generates fluent text, but that it makes the path from a generated statement back to source evidence visible and reviewable. The implementation is suitable as a third-year engineering project and provides a clear foundation for measurable research on retrieval quality, citation correctness, and human trust in literature-review tools. Quantitative claims about effectiveness remain intentionally deferred until a labelled benchmark and human evaluation are completed.

## References

1. S. Robertson and H. Zaragoza, “The Probabilistic Relevance Framework: BM25 and Beyond,” *Foundations and Trends in Information Retrieval*, 2009.
2. G. V. Cormack, C. L. A. Clarke, and S. Büttcher, “Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods,” *SIGIR*, 2009.
3. P. Lewis et al., “Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks,” *NeurIPS*, 2020.
4. N. Reimers and I. Gurevych, “Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks,” *EMNLP-IJCNLP*, 2019.
5. S. Xiao et al., “C-Pack: Packaged Resources To Advance General Chinese Embedding,” arXiv preprint arXiv:2309.07597, 2023. The BGE family is used by ResearchX as a compact embedding option.
6. PyMuPDF documentation, “Python Bindings for MuPDF,” accessed 2026.
8. Chroma documentation, “Open-Source Embedding Database,” accessed 2026.
