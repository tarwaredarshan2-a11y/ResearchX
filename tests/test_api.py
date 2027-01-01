import asyncio
import io
import threading
from types import SimpleNamespace

from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

import backend.main as main


class FakeOrchestrator:
    def __init__(self):
        self.state = {
            "papers": [
                {"paper_id": "paper-1", "name": "Example.pdf", "page_count": 3, "status": "Processed", "path": "private/path.pdf"},
            ],
            "last_analysis": {},
        }

    def process_uploads(self, uploads):
        uploaded = uploads[0]
        self.state["papers"].append({
            "paper_id": "paper-2",
            "name": uploaded.name,
            "page_count": 1,
            "status": "Processed",
        })
        return [SimpleNamespace(
            paper_id="paper-2",
            name=uploaded.name,
            page_count=1,
            status="Processed",
            error="",
        )]

    def delete_paper(self, paper_id):
        if not any(paper["paper_id"] == paper_id for paper in self.state["papers"]):
            return False
        self.state["papers"] = [paper for paper in self.state["papers"] if paper["paper_id"] != paper_id]
        return True

    def analyze(self, question, paper_ids=None):
        result = {"question": question, "answer": "Answer from evidence.", "evidence": [], "paper_scope": paper_ids}
        self.state["last_analysis"] = result
        return result

    def summarize_paper(self, paper_id):
        return {"paper_id": paper_id, "name": "Example.pdf", "summary": "Summary [Example, p.1]", "evidence": []}


def test_frontend_is_served_without_the_mock_papers():
    client = TestClient(main.app)

    response = client.get("/")

    assert response.status_code == 200
    assert "Research Workspace" in response.text
    assert "Vaswani et al." not in response.text
    assert "/static/js/app.js" in response.text
    assert client.get("/static/css/style.css").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200


def test_health_endpoint_does_not_initialize_the_vector_index(monkeypatch):
    monkeypatch.setattr(main, "_orchestrator", None)
    client = TestClient(main.app)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert main._orchestrator is None


def test_paper_listing_does_not_return_local_file_paths(monkeypatch):
    orchestrator = FakeOrchestrator()
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    client = TestClient(main.app)

    response = client.get("/api/papers")

    assert response.status_code == 200
    assert response.json()["papers"] == [
        {"paper_id": "paper-1", "name": "Example.pdf", "page_count": 3, "status": "Processed"}
    ]
    assert "path" not in response.text


def test_upload_endpoint_passes_named_pdf_stream_to_existing_pipeline(monkeypatch):
    orchestrator = FakeOrchestrator()
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    client = TestClient(main.app)

    response = client.post(
        "/api/papers",
        files=[("files", ("new-paper.pdf", b"%PDF-1.7 test", "application/pdf"))],
    )

    assert response.status_code == 200
    assert response.json()["results"][0]["name"] == "new-paper.pdf"
    assert response.json()["results"][0]["status"] == "Processed"
    assert "private/path.pdf" not in response.text


def test_upload_processing_runs_off_the_async_event_loop(monkeypatch):
    orchestrator = FakeOrchestrator()
    orchestrator.processing_thread = None
    orchestrator.processing_thread_owns_state_lock = False
    process_uploads = orchestrator.process_uploads

    def track_processing_thread(uploads):
        orchestrator.processing_thread = threading.get_ident()
        orchestrator.processing_thread_owns_state_lock = main._state_lock._is_owned()
        return process_uploads(uploads)

    orchestrator.process_uploads = track_processing_thread
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    event_loop_thread = threading.get_ident()

    response = asyncio.run(
        main.upload_papers(
            [UploadFile(filename="new-paper.pdf", file=io.BytesIO(b"%PDF-1.7 test"))]
        )
    )

    assert response["results"][0]["status"] == "Processed"
    assert orchestrator.processing_thread != event_loop_thread
    assert orchestrator.processing_thread_owns_state_lock


def test_upload_endpoint_rejects_non_pdf(monkeypatch):
    monkeypatch.setattr(main, "get_orchestrator", lambda: FakeOrchestrator())
    client = TestClient(main.app)

    response = client.post(
        "/api/papers",
        files=[("files", ("notes.txt", b"not a PDF", "text/plain"))],
    )

    assert response.status_code == 415


def test_upload_endpoint_limits_total_size_across_multiple_pdfs(monkeypatch):
    orchestrator = FakeOrchestrator()
    monkeypatch.setattr(main, "MAX_TOTAL_UPLOAD_BYTES", 12)
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    client = TestClient(main.app)

    response = client.post(
        "/api/papers",
        files=[
            ("files", ("first.pdf", b"%PDF-1.7", "application/pdf")),
            ("files", ("second.pdf", b"%PDF-1.7", "application/pdf")),
        ],
    )

    assert response.status_code == 413
    assert "total request limit" in response.json()["detail"]
    assert len(orchestrator.state["papers"]) == 1


def test_delete_endpoint_removes_a_paper(monkeypatch):
    orchestrator = FakeOrchestrator()
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    client = TestClient(main.app)

    response = client.delete("/api/papers/paper-1")

    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert response.json()["papers"] == []


def test_individual_paper_summary_endpoint(monkeypatch):
    monkeypatch.setattr(main, "get_orchestrator", lambda: FakeOrchestrator())
    client = TestClient(main.app)

    response = client.get("/api/papers/paper-1/summary")

    assert response.status_code == 200
    assert response.json()["summary"] == "Summary [Example, p.1]"


def test_analysis_export_endpoint_serves_markdown_and_csv(monkeypatch):
    orchestrator = FakeOrchestrator()
    orchestrator.state["last_analysis"] = {
        "question": "Compare methods",
        "answer": "Evidence-based answer.",
        "matrix": [{
            "Paper": "Example.pdf",
            "Research Problem": "A source-backed problem.",
            "paper_id": "paper-1",
            "field_evidence": {
                "Research Problem": {
                    "paper": "Example.pdf",
                    "page": 1,
                    "quote": "A source-backed problem.",
                    "evidence_type": "Source statement",
                }
            },
        }],
        "gaps": [],
        "evidence": [],
    }
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    client = TestClient(main.app)

    markdown = client.get("/api/analysis/export?format=markdown")
    csv_export = client.get("/api/analysis/export?format=csv")

    assert markdown.status_code == 200
    assert "Evidence-based answer." in markdown.text
    assert csv_export.status_code == 200
    assert "Supporting Quote" in csv_export.text
    assert "A source-backed problem." in csv_export.text


def test_upload_analyze_export_workflow(monkeypatch):
    orchestrator = FakeOrchestrator()
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    client = TestClient(main.app)

    upload = client.post(
        "/api/papers",
        files=[("files", ("workflow-paper.pdf", b"%PDF-1.7 test", "application/pdf"))],
    )
    paper_id = upload.json()["results"][0]["paper_id"]
    analysis = client.post(
        "/api/analyze",
        json={"question": "Summarize the evidence", "paper_ids": [paper_id]},
    )
    export = client.get("/api/analysis/export?format=markdown")

    assert upload.status_code == 200
    assert analysis.status_code == 200
    assert analysis.json()["paper_scope"] == [paper_id]
    assert export.status_code == 200
    assert "Answer from evidence." in export.text


def test_analysis_scope_rejects_unknown_paper_ids(monkeypatch):
    monkeypatch.setattr(main, "get_orchestrator", lambda: FakeOrchestrator())
    client = TestClient(main.app)

    response = client.post(
        "/api/analyze",
        json={"question": "Compare the methods", "paper_ids": ["not-in-library"]},
    )

    assert response.status_code == 400


def test_analysis_uses_explicit_paper_scope(monkeypatch):
    orchestrator = FakeOrchestrator()
    monkeypatch.setattr(main, "get_orchestrator", lambda: orchestrator)
    client = TestClient(main.app)

    response = client.post(
        "/api/analyze",
        json={"question": "Compare the methods", "paper_ids": ["paper-1"]},
    )

    assert response.status_code == 200
    assert response.json()["paper_scope"] == ["paper-1"]
