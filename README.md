# ResearchX

ResearchX is a local FastAPI + HTML/CSS/JavaScript research assistant for exploring a selected collection of research-paper PDFs. It indexes page-level text, retrieves passages using dense and lexical search, and helps researchers inspect citations, compare extracted information, and prepare a working manuscript draft.

ResearchX is a research aid, not an autonomous literature-review or paper-submission system. Retrieval can miss relevant passages, heuristic claim labels can be wrong, generated text can contain unsupported statements, and all findings and citations require human review.

## Features

- Upload and index multiple PDF papers; duplicate file contents are detected by SHA-256.
- Upload requests are limited to 50 MiB total, with an additional 50 MiB per-file limit.
- Select which indexed papers are in scope for an analysis.
- Generate an individual paper summary with source/page references.
- Retrieve passages using dense embeddings, BM25, and weighted Reciprocal Rank Fusion (RRF).
- Review evidence with paper and page references.
- Inspect a source-linked comparative matrix, heuristic answer-claim checks, cross-paper differences, and candidate research gaps.
- Export the evidence matrix to CSV and the analysis to Markdown.
- Edit a working research draft and download it as Markdown or LaTeX.
- Download BibTeX entries for the papers in the current analysis scope. Missing bibliographic metadata is disclosed rather than inferred from filenames.
- Continue using extractive answers when the configured LLM provider is unavailable.

## Requirements

- Python 3.10 or newer.
- Packages listed in `backend/requirements.txt`.
- Internet access the first time the embedding model is downloaded.
- An OpenRouter or Gemini API key only if you want LLM-generated answers. The key is optional; extractive answers do not require it.

## Installation

From the repository directory, create and activate a virtual environment, then install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
```

On macOS or Linux, activate the environment with:

```bash
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
```

## Configuration

Create a local `.env` file in the repository root. Do not commit this file or share API keys.

For OpenRouter:

```dotenv
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=your_openrouter_api_key
OPENROUTER_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
```

To use Gemini instead:

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key
```

`OPENROUTER_MODEL` is optional and defaults to `nvidia/nemotron-3-ultra-550b-a55b:free`. `GEMINI_MODEL` is currently configured in `backend/config.py` as `gemini-1.5-flash`. If `LLM_PROVIDER` is omitted, the client defaults to Gemini. Set the provider to `openrouter` or `gemini`; unsupported provider names are reported as configuration errors.

LLM requests receive a system instruction to answer from retrieved evidence and preserve paper/page references. This instruction does not guarantee factual correctness. If no evidence is retrieved, the answer is `Insufficient evidence found in the uploaded literature.` If the selected provider has no key or a request fails, ResearchX uses an extractive answer built from retrieved passages; verify that answer against the cited source.

## Run the web app

```bash
python -m uvicorn backend.main:app --reload
```

Open `http://127.0.0.1:8000` for the supplied ResearchX interface. FastAPI serves the files in `frontend/` and exposes the processing API under `/api`; `/docs` shows the API schema. `backend/main.py` uses the existing PDF, retrieval, evidence, LLM, and orchestration implementation.

The application keeps its local runtime data under `backend/`: uploaded PDFs in `backend/uploads/`, the ChromaDB index in `backend/vector_db/`, and application state in `backend/state.json`. The existing corpus and vector index were moved with the backend. Back up these paths before moving or removing research data. The state file is written atomically; malformed or unreadable state is reported rather than silently replaced with an empty corpus.

## Workflow

1. Upload PDF papers to **Your Research Library**.
2. Select the papers to include in the analysis.
3. Ask a research question or choose a suggested question.
4. Inspect retrieved evidence and its paper/page references in the synthesis view.
5. Use a paper's summary control for an individual-paper summary.
6. Review matrix field values and open each field's source quotation and page reference.
7. Inspect claim-check warnings, cross-paper passages, and candidate gaps; accept or reject suggestions only after source review.
8. Export the matrix as CSV or the complete analysis as Markdown.
9. Edit the working draft and download Markdown or LaTeX.
10. Complete the researcher's own results, verify references, and apply the target venue's requirements before submission.

ResearchX does not deploy or submit the manuscript, run the paper's experiments, or produce validated experimental results.

## Retrieval

PDF text is extracted page by page with PyMuPDF. Pages are split into chunks of 900 characters with 150 characters of overlap by default. Scanned PDFs without an extractable text layer are not OCR-processed.

Dense retrieval uses `BAAI/bge-small-en-v1.5` and persistent ChromaDB storage. BM25 provides lexical retrieval. The default weighted RRF configuration is:

```text
RRF(d) = 0.65 / (60 + dense_rank(d))
       + 0.35 / (60 + sparse_rank(d))
```

The default retrieval depth is eight passages. A paper scope is applied by paper ID; an explicitly empty paper scope returns no results.

## Interpretation and limitations

- Claim review is a lexical-overlap and negation heuristic, not a dedicated Natural Language Inference model. The answer-claim checks and citation matching can miss errors and are not guarantees of factual correctness.
- Evidence confidence is a bucket derived from retrieval score, not a probability that a claim is true.
- Comparison fields are extracted heuristically from indexed passages for the selected papers. Each detected field stores a supporting sentence and its source page; `Not Reported` means no matching statement was extracted, not necessarily that the paper never reports it.
- Candidate research gaps are keyword-based groupings of retrieved limitations. They do not establish novelty or confirm that a genuine gap exists.
- PDF extraction can lose table structure, equations, reading order, and footnotes. Image-only PDFs require OCR outside the current implementation.
- Bibliographic author, year, DOI, and venue metadata are not automatically extracted. Review and complete references before using them.
- The LLM prompt requests evidence-only answers, but model output can still be incorrect or unsupported. Review all generated text and citations against the original papers.
- Research-gap labels mark directly stated future-work/research-gap language as `Explicitly stated`; candidates inferred from limitations without an explicit gap statement are `Inferred`. These are heuristic classifications, not novelty findings.
- The labeled evaluation case file is currently empty. Evaluation functions and metrics are prepared, but no retrieval, extraction, citation, or claim-verification results have been measured.
- ResearchX should not be described as having validated retrieval or answer-quality performance until the evaluation set is manually annotated and experiments are run.

## Tests

Run the existing test suite with:

```bash
python -m pytest -q
```

The tests cover core PDF chunking, retrieval, evidence records, heuristic verification, exports, provider request formatting, state persistence, matrix provenance, and evaluation metric calculations. Passing unit tests are not a substitute for a populated benchmark or human evaluation.

GitHub Actions runs the test suite on pull requests and pushes to `main`.

## Project structure

```text
ResearchX/
├── backend/
│   ├── main.py                 # FastAPI endpoints and frontend hosting
│   ├── config.py               # Backend settings and runtime data paths
│   ├── requirements.txt
│   ├── uploads/                 # Uploaded PDFs (local runtime data)
│   ├── vector_db/               # Persistent ChromaDB index (local runtime data)
│   ├── state.json               # Persisted library and analysis state (created at runtime)
│   └── utils/                   # PDF, retrieval, evidence, LLM, exports, evaluation, and orchestration
├── frontend/
│   ├── index.html              # Supplied ResearchX interface
│   ├── css/style.css
│   ├── js/app.js               # Upload, selection, analysis, review, and draft flows
│   └── assets/
├── tests/
└── README.md
```

`data/benchmarks/`, `PAPER_MANUSCRIPT.md`, `.env`, and other research or local configuration files are auxiliary repository artifacts, not application runtime directories. `.env` contains private local configuration and must not be committed. The FastAPI routes provide health status, paper listing/upload/removal/summary, scoped analysis, literature insights, CSV/Markdown analysis exports, draft read/save/export, and review-status updates. The application has one primary UI: the static frontend served by FastAPI.
