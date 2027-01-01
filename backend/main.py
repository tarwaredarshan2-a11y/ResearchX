from __future__ import annotations

import hashlib
import io
import os
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .config import APP_NAME, REVIEW_STATUSES
from .utils.exports import analysis_to_markdown, build_bibtex, matrix_to_csv
from .utils.orchestrator import ResearchOrchestrator, draft_to_latex, save_state


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_TOTAL_UPLOAD_BYTES = 50 * 1024 * 1024
_state_lock = threading.RLock()
_orchestrator: ResearchOrchestrator | None = None

app = FastAPI(title=APP_NAME, version="1.0.0")


class AnalysisRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    paper_ids: list[str] = Field(min_length=1)


class DraftRequest(BaseModel):
    markdown: str = Field(max_length=200_000)


class ReviewRequest(BaseModel):
    kind: Literal["evidence", "gap"]
    item: dict
    status: Literal["AI Suggested", "Human Reviewed", "Approved", "Rejected"]


def get_orchestrator() -> ResearchOrchestrator:
    global _orchestrator
    with _state_lock:
        if _orchestrator is None:
            _orchestrator = ResearchOrchestrator()
        return _orchestrator


def public_paper(paper: dict) -> dict:
    return {
        "paper_id": paper.get("paper_id", ""),
        "name": paper.get("name", "Untitled paper"),
        "page_count": paper.get("page_count", 0),
        "status": paper.get("status", "Unknown"),
    }


def _process_uploads(upload_items: list[io.BytesIO]) -> dict:
    with _state_lock:
        orchestrator = get_orchestrator()
        results = orchestrator.process_uploads(upload_items)
        return {
            "results": [
                {
                    "paper_id": result.paper_id,
                    "name": result.name,
                    "page_count": result.page_count,
                    "status": result.status,
                    "error": result.error,
                }
                for result in results
            ],
            "papers": [public_paper(paper) for paper in orchestrator.state.get("papers", [])],
        }


@app.get("/api/health")
def health() -> dict:
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    return {
        "status": "ok",
        "application": APP_NAME,
        "llm_provider": provider,
    }


@app.get("/api/papers")
def list_papers() -> dict:
    with _state_lock:
        orchestrator = get_orchestrator()
        return {"papers": [public_paper(paper) for paper in orchestrator.state.get("papers", [])]}


@app.post("/api/papers")
async def upload_papers(files: list[UploadFile] = File(...)) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one PDF to upload.")

    upload_items: list[io.BytesIO] = []
    total_upload_bytes = 0
    for upload in files:
        filename = Path(upload.filename or "").name
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=415, detail=f"{filename or 'File'} is not a PDF.")
        remaining_bytes = MAX_TOTAL_UPLOAD_BYTES - total_upload_bytes
        read_limit = min(MAX_UPLOAD_BYTES, remaining_bytes) + 1
        content = await upload.read(read_limit)
        if len(content) > MAX_UPLOAD_BYTES:
            limit_mib = MAX_UPLOAD_BYTES // (1024 * 1024)
            raise HTTPException(status_code=413, detail=f"{filename} exceeds the {limit_mib} MiB file limit.")
        if len(content) > remaining_bytes:
            limit_mib = MAX_TOTAL_UPLOAD_BYTES // (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"Uploads exceed the {limit_mib} MiB total request limit.",
            )
        if not content:
            raise HTTPException(status_code=400, detail=f"{filename} is empty.")
        total_upload_bytes += len(content)
        named_file = io.BytesIO(content)
        named_file.name = filename
        upload_items.append(named_file)

    return await run_in_threadpool(_process_uploads, upload_items)


@app.delete("/api/papers/{paper_id}")
def remove_paper(paper_id: str) -> dict:
    with _state_lock:
        orchestrator = get_orchestrator()
        if not orchestrator.delete_paper(paper_id):
            raise HTTPException(status_code=404, detail="Paper was not found.")
        return {"deleted": True, "papers": [public_paper(paper) for paper in orchestrator.state.get("papers", [])]}


@app.get("/api/papers/{paper_id}/summary")
def summarize_paper(paper_id: str) -> dict:
    with _state_lock:
        result = get_orchestrator().summarize_paper(paper_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result


@app.post("/api/analyze")
def analyze(request: AnalysisRequest) -> dict:
    with _state_lock:
        orchestrator = get_orchestrator()
        paper_ids = set(request.paper_ids)
        known_ids = {paper.get("paper_id") for paper in orchestrator.state.get("papers", [])}
        unknown_ids = paper_ids - known_ids
        if unknown_ids:
            raise HTTPException(status_code=400, detail="Analysis scope contains papers that are not in the library.")
        result = orchestrator.analyze(request.question.strip(), paper_ids=request.paper_ids)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result


@app.get("/api/analysis")
def get_analysis() -> dict:
    with _state_lock:
        return get_orchestrator().state.get("last_analysis", {})


@app.get("/api/analysis/export")
def export_analysis(format: Literal["csv", "markdown"] = "markdown") -> Response:
    with _state_lock:
        analysis = get_orchestrator().state.get("last_analysis", {})
        if not analysis.get("answer"):
            raise HTTPException(status_code=404, detail="Run an analysis before exporting results.")
        if format == "csv":
            return Response(
                content=matrix_to_csv(analysis.get("matrix", [])),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="researchx-evidence-matrix.csv"'},
            )
        return Response(
            content=analysis_to_markdown(analysis),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="researchx-analysis.md"'},
        )


@app.get("/api/insights")
def get_insights() -> dict:
    with _state_lock:
        analysis = get_orchestrator().state.get("last_analysis", {})
        return {
            "matrix": analysis.get("matrix", []),
            "gaps": analysis.get("gaps", []),
            "disagreements": analysis.get("disagreements", []),
        }


@app.get("/api/draft")
def get_draft(format: Literal["markdown", "latex"] = "markdown") -> dict:
    with _state_lock:
        draft = get_orchestrator().state.get("last_analysis", {}).get("draft", "")
        if format == "latex":
            return {"content": draft_to_latex(draft), "filename": "researchx-draft.tex"}
        return {"content": draft, "filename": "researchx-draft.md"}


@app.get("/api/references.bib", response_class=PlainTextResponse)
def download_references() -> str:
    with _state_lock:
        orchestrator = get_orchestrator()
        analysis = orchestrator.state.get("last_analysis", {})
        scope = analysis.get("paper_scope")
        papers = orchestrator.state.get("papers", [])
        if scope is not None:
            selected = set(scope)
            papers = [paper for paper in papers if paper.get("paper_id") in selected]
        return build_bibtex(papers)


@app.put("/api/draft")
def save_draft(request: DraftRequest) -> dict:
    with _state_lock:
        orchestrator = get_orchestrator()
        analysis = orchestrator.state.setdefault("last_analysis", {})
        analysis["draft"] = request.markdown
        save_state(orchestrator.state)
        return {"saved": True}


@app.patch("/api/reviews")
def update_review(request: ReviewRequest) -> dict:
    if request.status not in REVIEW_STATUSES:
        raise HTTPException(status_code=400, detail="Unsupported review status.")
    item = request.item
    source = f"{request.kind}:{item.get('paper', '')}:{item.get('page', '')}:{item.get('title', item.get('passage', ''))}"
    key = hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]
    with _state_lock:
        orchestrator = get_orchestrator()
        statuses = orchestrator.state.setdefault("review_statuses", {})
        statuses[key] = request.status
        save_state(orchestrator.state)
        return {"saved": True, "status": request.status}


@app.get("/", include_in_schema=False)
def frontend() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
