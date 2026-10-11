(() => {
  "use strict";

  const api = "/api";
  const selectedPapers = new Set();
  let initializedSelection = false;
  let libraryOperation = null;
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[character]);
  }

  async function request(path, options = {}) {
    const response = await fetch(`${api}${path}`, options);
    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await response.json()
      : await response.text();
    if (!response.ok) {
      throw new Error(typeof payload === "object" ? payload.detail : payload);
    }
    return payload;
  }

  function notify(message, kind = "info") {
    let notice = $("#rxNotice");
    if (!notice) {
      notice = document.createElement("div");
      notice.id = "rxNotice";
      notice.className = "rx-notice";
      notice.setAttribute("role", "status");
      $("#dropzoneArea")?.insertAdjacentElement("afterend", notice);
    }
    if (notice) {
      notice.dataset.kind = kind;
      notice.textContent = message;
      notice.hidden = false;
    }
  }

  function setCorpusCount(count) {
    const docCount = $("#sidebarDocCount");
    const loadedCount = $("#sidebarLoadedBadge");
    if (docCount) docCount.textContent = `${count} Docs`;
    if (loadedCount) loadedCount.textContent = String(count);
    const metric = $("#memoryMetric");
    if (metric) metric.textContent = `${count} papers indexed`;
  }

  function updateSelectionDisplay() {
    const cards = $$(".paper-card", $("#paperListContainer"));
    const selected = cards.filter((card) => selectedPapers.has(card.dataset.id));
    const counter = $("#selectionCounter");
    if (counter) counter.textContent = `${selected.length} of ${cards.length} papers selected`;
    for (const card of cards) {
      const checked = selectedPapers.has(card.dataset.id);
      card.dataset.selected = String(checked);
      const checkbox = $(".paper-checkbox", card);
      if (checkbox) checkbox.checked = checked;
      card.classList.toggle("bg-surface-container-low", checked);
      card.classList.toggle("bg-surface-container-lowest", !checked);
      card.classList.toggle("opacity-85", !checked);
      const indicator = $(".checkbox-indicator", card);
      indicator?.classList.toggle("bg-primary-container", checked);
      indicator?.classList.toggle("text-on-primary", checked);
      indicator?.classList.toggle("bg-surface-container-high", !checked);
      indicator?.classList.toggle("text-transparent", !checked);
    }
    const analyzeButton = $("#analyzeBtn");
    if (analyzeButton) analyzeButton.disabled = selected.length === 0 || libraryOperation !== null;
  }

  function setLibraryOperation(operation) {
    libraryOperation = operation;
    const busy = operation !== null;
    const dropzone = $("#dropzoneArea");
    if (dropzone) dropzone.setAttribute("aria-busy", String(operation === "upload"));
    const uploadButton = dropzone?.querySelector("button");
    if (uploadButton) uploadButton.disabled = busy;
    for (const button of $$(".delete-btn, #selectAllBtn, #clearSelectionBtn")) {
      button.disabled = busy;
    }
    updateSelectionDisplay();
  }

  function makePaperCard(paper) {
    const card = document.createElement("article");
    const selected = selectedPapers.has(paper.paper_id);
    const name = escapeHtml(paper.name);
    card.className = `paper-card flex items-start justify-between p-space-md rounded-lg transition-all group cursor-pointer ${selected ? "bg-surface-container-low" : "bg-surface-container-lowest opacity-85"}`;
    card.dataset.id = paper.paper_id;
    card.dataset.selected = String(selected);
    card.innerHTML = `
      <div class="flex items-start gap-space-sm min-w-0">
        <label class="relative flex items-center justify-center mt-0.5 cursor-pointer">
          <input ${selected ? "checked" : ""} class="paper-checkbox sr-only" type="checkbox" aria-label="Include ${name} in analysis"/>
          <span class="checkbox-indicator w-4 h-4 rounded ${selected ? "bg-primary-container text-on-primary" : "bg-surface-container-high text-transparent"} flex items-center justify-center transition-all">
            <span class="material-symbols-outlined text-[13px] font-bold">check</span>
          </span>
        </label>
        <div class="w-8 h-8 rounded-lg bg-surface-container-lowest flex items-center justify-center flex-shrink-0 text-primary shadow-sm mt-0.5">
          <span class="material-symbols-outlined text-[18px]">picture_as_pdf</span>
        </div>
        <div class="flex flex-col min-w-0">
          <h3 class="font-headline-sm text-[14px] text-on-surface font-semibold truncate leading-tight" title="${name}">${name}</h3>
          <div class="flex flex-wrap items-center gap-2 mt-1">
            <span class="inline-flex items-center gap-1 font-label-mono text-[10px] text-primary font-medium bg-surface-container-lowest px-1.5 py-0.5 rounded">${escapeHtml(paper.status || "Indexed")}</span>
            <span class="font-label-mono text-[11px] text-secondary">${Number(paper.page_count) || 0} pages</span>
          </div>
        </div>
      </div>
      <div class="flex items-center ml-2 flex-shrink-0">
        <button aria-label="Summarize ${name}" class="summary-btn p-1 text-secondary hover:text-primary hover:bg-surface-container-lowest rounded" type="button" title="Summarize paper">
          <span class="material-symbols-outlined text-[16px]">summarize</span>
        </button>
        <button aria-label="Remove ${name}" class="delete-btn p-1 text-secondary hover:text-error hover:bg-surface-container-lowest rounded" type="button">
          <span class="material-symbols-outlined text-[16px]">delete_outline</span>
        </button>
      </div>`;
    return card;
  }

  function renderPapers(papers) {
    const container = $("#paperListContainer");
    if (!container) return;
    const availableIds = new Set(papers.map((paper) => paper.paper_id));
    for (const id of selectedPapers) {
      if (!availableIds.has(id)) selectedPapers.delete(id);
    }
    container.replaceChildren(...papers.map(makePaperCard));
    if (!papers.length) {
      const empty = document.createElement("p");
      empty.className = "font-body-sm text-secondary";
      empty.textContent = "Upload a PDF to create your research library.";
      container.append(empty);
    }
    setCorpusCount(papers.length);
    updateSelectionDisplay();
  }

  function verificationBadge(status) {
    const colors = {
      ENTAILED: "bg-[#dcfce7] text-[#15803d]",
      NEUTRAL: "bg-[#fef3c7] text-[#b45309]",
      CONTRADICTED: "bg-[#fee2e2] text-[#b91c1c]",
    };
    return `<span class="font-label-mono text-[10px] font-bold px-2 py-1 rounded ${colors[status] || colors.NEUTRAL}">${escapeHtml(status || "NEUTRAL")} · heuristic</span>`;
  }

  function renderEvidence(evidence) {
    if (!evidence.length) return '<p class="font-body-sm text-secondary">No evidence passages were retrieved.</p>';
    return evidence.map((item, index) => `
      <details class="group rounded-lg bg-surface-container-low overflow-hidden" ${index < 2 ? "open" : ""}>
        <summary class="flex items-center justify-between gap-2 p-space-md cursor-pointer select-none hover:bg-surface-container list-none">
          <span class="min-w-0">
            <span class="font-headline-sm text-[13px] font-semibold text-on-surface">${escapeHtml(item.paper)}</span>
            <span class="font-label-mono text-[11px] text-secondary"> · p. ${escapeHtml(item.page)} · ${escapeHtml(item.section || "Unknown section")}</span>
          </span>
          ${verificationBadge(item.verification_status)}
        </summary>
        <div class="px-space-md pb-space-md pt-1 font-body-sm text-body-sm text-on-surface-variant bg-surface-container-low/50">${escapeHtml(item.passage)}</div>
        <div class="px-space-md pb-space-sm flex flex-wrap gap-1">
          ${["AI Suggested", "Human Reviewed", "Approved", "Rejected"].map((status) => `<button class="review-action px-2 py-1 rounded bg-surface-container-lowest text-[10px] text-secondary hover:text-primary" type="button" data-kind="evidence" data-index="${index}" data-status="${escapeHtml(status)}">${escapeHtml(status)}</button>`).join("")}
        </div>
      </details>`).join("");
  }

  function renderMatrix(matrix) {
    if (!matrix.length) return '<p class="font-body-sm text-secondary">No comparison matrix was produced.</p>';
    const fields = ["Research Problem", "Methodology", "Models or Algorithms", "Dataset", "Evaluation Metrics", "Reported Results", "Limitations", "Future Directions"];
    return `<div class="rx-scroll"><table class="rx-data-table"><thead><tr><th>Paper</th>${fields.map((field) => `<th>${escapeHtml(field)}</th>`).join("")}</tr></thead><tbody>${matrix.map((row) => `<tr><th>${escapeHtml(row.Paper)}</th>${fields.map((field) => {
      const source = row.field_evidence?.[field];
      const value = escapeHtml(row[field] || "Not Reported");
      const citation = source ? `<details class="mt-1"><summary class="cursor-pointer text-primary text-[11px]">${escapeHtml(source.paper)}, p.${escapeHtml(source.page)}</summary><blockquote class="mt-1 text-[11px] whitespace-normal">${escapeHtml(source.quote)}</blockquote></details>` : "";
      return `<td>${value}${citation}</td>`;
    }).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  function renderGaps(gaps) {
    if (!gaps.length) return '<p class="font-body-sm text-secondary">No candidate limitation patterns were found. This does not establish that no research gap exists.</p>';
    return gaps.map((gap, index) => `
      <article class="p-space-md rounded-lg bg-surface-container-low flex flex-col gap-2">
        <h4 class="font-headline-sm text-[14px] font-semibold">${escapeHtml(gap.title || "Candidate research gap")} · ${escapeHtml(gap.gap_type || "Unclassified")}</h4>
        <p class="font-body-sm text-body-sm text-on-surface-variant">${escapeHtml(gap.description || "")}</p>
        <p class="font-label-mono text-[10px] text-secondary">Candidate only; not a novelty claim.</p>
        <details><summary class="cursor-pointer text-primary text-[11px]">Inspect supporting passages (${(gap.evidence || []).length})</summary>
          <ul class="mt-2 flex flex-col gap-2">${(gap.evidence || []).map((item) => `<li class="text-[12px]">[${escapeHtml(item.paper)}, p.${escapeHtml(item.page)}] ${escapeHtml(item.passage)}</li>`).join("")}</ul>
        </details>
        <div class="flex flex-wrap gap-1">${["Human Reviewed", "Approved", "Rejected"].map((status) => `<button class="review-action px-2 py-1 rounded bg-surface-container-lowest text-[10px] text-secondary hover:text-primary" type="button" data-kind="gap" data-index="${index}" data-status="${escapeHtml(status)}">${status}</button>`).join("")}</div>
      </article>`).join("");
  }

  function renderVerification(items) {
    if (!items.length) return '<p class="font-body-sm text-secondary">No answer claims were available for verification.</p>';
    return items.map((item) => `
      <article class="p-space-sm rounded-lg bg-surface-container-low">
        <p class="font-body-sm">${escapeHtml(item.claim)}</p>
        <p class="font-label-mono text-[10px] text-secondary mt-1">${escapeHtml(item.status)} · lexical heuristic; not a factuality guarantee</p>
        ${item.citation_missing ? '<p class="text-[11px] text-error">No page-level citation was found for this claim.</p>' : ""}
        ${item.citation_warning ? '<p class="text-[11px] text-error">At least one citation does not match the retrieved evidence.</p>' : ""}
        ${item.quotation_warning ? '<p class="text-[11px] text-error">A quoted passage could not be matched to the retrieved source text.</p>' : ""}
        ${item.supporting_evidence?.length ? `<ul class="mt-1 text-[11px]">${item.supporting_evidence.map((source) => `<li>[${escapeHtml(source.paper)}, p.${escapeHtml(source.page)}] ${escapeHtml(source.passage)}</li>`).join("")}</ul>` : ""}
      </article>`).join("");
  }

  function renderDisagreements(items) {
    if (!items.length) return '<p class="font-body-sm text-secondary">No pairwise evidence comparison is available.</p>';
    return items.map((item) => `
      <details class="p-space-sm rounded-lg bg-surface-container-low">
        <summary class="cursor-pointer text-[12px] font-semibold">${escapeHtml(item["Paper A"])} ↔ ${escapeHtml(item["Paper B"])}: ${escapeHtml(item.Category)}</summary>
        <p class="mt-1 text-[12px]">${escapeHtml(item.Reason)}</p>
        <ul class="mt-1 text-[11px]">${(item.evidence || []).map((source) => `<li>[${escapeHtml(source.paper)}, p.${escapeHtml(source.page)}] ${escapeHtml(source.passage)}</li>`).join("")}</ul>
      </details>`).join("");
  }

  function ensureDraftPanel() {
    let panel = $("#draftPanel");
    if (panel) return panel;
    panel = document.createElement("section");
    panel.id = "draftPanel";
    panel.hidden = true;
    panel.className = "flex flex-col gap-space-md bg-surface-container-lowest p-space-lg rounded-xl shadow-sm border border-outline-variant/40 mt-space-lg";
    panel.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div><h2 class="font-headline-sm text-headline-sm font-semibold">Working research draft</h2>
        <p class="font-body-sm text-secondary">Review and edit before using this draft in a submission.</p></div>
        <div class="flex gap-2">
          <button id="saveDraftBtn" class="px-3 py-2 rounded-lg bg-primary text-white text-[12px] font-semibold" type="button">Save draft</button>
          <button id="downloadMarkdownBtn" class="px-3 py-2 rounded-lg bg-surface-container text-primary text-[12px] font-semibold" type="button">Markdown</button>
          <button id="downloadLatexBtn" class="px-3 py-2 rounded-lg bg-surface-container text-primary text-[12px] font-semibold" type="button">LaTeX</button>
        </div>
      </div>
      <textarea id="draftEditor" class="rx-field" aria-label="Research draft" placeholder="Analyze selected papers to create a working draft."></textarea>
      <p class="font-label-mono text-[10px] text-secondary">Draft text is a starting point. Verify all claims, citations, and venue requirements.</p>`;
    $("#synthesisCard")?.insertAdjacentElement("afterend", panel);
    return panel;
  }

  function renderAnalysis(analysis) {
    const card = $("#synthesisCard");
    const results = $("#analysisResults");
    if (!card || !results) return;
    if (!analysis?.answer) {
      card.hidden = true;
      ensureDraftPanel().hidden = true;
      return;
    }
    const evidence = analysis.evidence || [];
    const matrix = analysis.matrix || [];
    const gaps = analysis.gaps || [];
    const sourceCount = new Set(evidence.map((item) => item.paper)).size;
    results.innerHTML = `
      <header class="flex flex-wrap items-center justify-between gap-2 pb-space-sm border-b border-outline-variant/30">
        <div class="flex items-center gap-2"><span class="w-2.5 h-2.5 rounded-full bg-primary-container"></span>
          <h2 class="font-headline-sm text-headline-sm font-semibold">Evidence-grounded synthesis</h2></div>
        <span class="font-label-mono text-[11px] px-2.5 py-1 rounded-full bg-surface-container text-primary">${sourceCount} source papers · ${evidence.length} passages</span>
      </header>
      <p class="font-label-mono text-[11px] text-secondary">Question: ${escapeHtml(analysis.question)}</p>
      <div class="p-space-md rounded-xl bg-surface-container-low text-on-surface font-body-md text-body-md leading-relaxed whitespace-pre-wrap">${escapeHtml(analysis.answer)}</div>
      <p class="font-label-mono text-[10px] text-secondary">Model output may be inaccurate. Check each statement against source passages.</p>
      <section class="flex flex-col gap-space-sm" id="evidenceResults">
        <h3 class="font-label-mono text-label-mono uppercase tracking-wider text-secondary font-semibold">Retrieved source passages</h3>
        ${renderEvidence(evidence)}
      </section>
      <section class="flex flex-col gap-space-sm" id="claimVerification">
        <h3 class="font-label-mono text-label-mono uppercase tracking-wider text-secondary font-semibold">Answer claim checks</h3>
        <p class="text-[11px] text-secondary">Heuristic review only; it does not guarantee factual correctness.</p>
        ${renderVerification(analysis.verifications || [])}
      </section>
      <section class="flex flex-col gap-space-sm" id="literatureMatrix">
        <h3 class="font-label-mono text-label-mono uppercase tracking-wider text-secondary font-semibold">Literature comparison</h3>
        ${renderMatrix(matrix)}
      </section>
      <section class="flex flex-col gap-space-sm" id="candidateGapSection">
        <h3 class="font-label-mono text-label-mono uppercase tracking-wider text-secondary font-semibold">Candidate limitations and gaps</h3>
        <p class="font-body-sm text-secondary">Suggestions from retrieved passages, not verified novelty claims.</p>
        ${renderGaps(gaps)}
      </section>
      <section class="flex flex-col gap-space-sm" id="paperComparisons">
        <h3 class="font-label-mono text-label-mono uppercase tracking-wider text-secondary font-semibold">Cross-paper differences to review</h3>
        ${renderDisagreements(analysis.disagreements || [])}
      </section>
      <div class="flex flex-wrap gap-2">
        <button id="showDraftBtn" class="px-3 py-2 rounded-lg bg-primary text-white text-[12px] font-semibold" type="button">Review working draft</button>
        <button id="exportMatrixCsvBtn" class="px-3 py-2 rounded-lg bg-surface-container text-primary text-[12px] font-semibold" type="button">Export matrix CSV</button>
        <button id="exportAnalysisMarkdownBtn" class="px-3 py-2 rounded-lg bg-surface-container text-primary text-[12px] font-semibold" type="button">Export analysis Markdown</button>
        <a href="/api/references.bib" download="references.bib" class="px-3 py-2 rounded-lg bg-surface-container text-primary text-[12px] font-semibold">Download scoped BibTeX</a>
      </div>`;
    card.hidden = false;
    ensureDraftPanel();
  }

  async function loadDraft() {
    const result = await request("/draft");
    const editor = $("#draftEditor");
    if (editor) editor.value = result.content || "";
  }

  function saveDownload(filename, content, type) {
    const anchor = document.createElement("a");
    const url = URL.createObjectURL(new Blob([content], { type }));
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function uploadFiles(fileList) {
    if (libraryOperation !== null) {
      notify("Wait for the current library operation to finish.", "error");
      return;
    }
    const files = [...fileList].filter((file) => file.name.toLowerCase().endsWith(".pdf"));
    if (!files.length) {
      notify("Choose PDF files to upload.", "error");
      return;
    }
    setLibraryOperation("upload");
    const body = new FormData();
    files.forEach((file) => body.append("files", file));
    notify(`Uploading and indexing ${files.length} PDF${files.length === 1 ? "" : "s"}…`);
    try {
      const result = await request("/papers", { method: "POST", body });
      const processed = result.results.filter((item) => item.status === "Processed").length;
      const duplicates = result.results.filter((item) => item.status === "Duplicate").length;
      const failed = result.results.filter((item) => item.status === "Failed");
      result.results
        .filter((item) => item.status === "Processed")
        .forEach((item) => selectedPapers.add(item.paper_id));
      renderPapers(result.papers);
      const messages = [`${processed} paper${processed === 1 ? "" : "s"} indexed`];
      if (duplicates) messages.push(`${duplicates} duplicate${duplicates === 1 ? "" : "s"} skipped`);
      notify(messages.join(" · "), failed.length ? "error" : "success");
      if (failed.length) notify(failed.map((item) => `${item.name}: ${item.error}`).join(" "), "error");
    } catch (error) {
      notify(error.message, "error");
      try {
        await refresh();
      } catch (refreshError) {
        notify(`${error.message} Library refresh failed: ${refreshError.message}`, "error");
      }
    } finally {
      setLibraryOperation(null);
    }
  }

  async function analyze() {
    const question = $("#researchQueryInput")?.value.trim() || "";
    if (!question) {
      notify("Enter a research question before analyzing.", "error");
      return;
    }
    if (!selectedPapers.size) {
      notify("Select at least one paper to analyze.", "error");
      return;
    }
    const button = $("#analyzeBtn");
    const label = $("#analyzeBtnText");
    const progress = $("#analysisProgressContainer");
    if (button) button.disabled = true;
    if (label) label.textContent = "Analyzing…";
    progress?.classList.remove("hidden");
    notify("Retrieving and reviewing evidence…");
    try {
      const result = await request("/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, paper_ids: [...selectedPapers] }),
      });
      renderAnalysis(result);
      const panel = ensureDraftPanel();
      panel.hidden = false;
      await loadDraft();
      notify("Analysis complete. Review cited passages before use.", "success");
      $("#synthesisCard")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      notify(error.message, "error");
    } finally {
      if (button) button.disabled = selectedPapers.size === 0;
      if (label) label.textContent = "Analyze Papers";
      progress?.classList.add("hidden");
    }
  }

  async function refresh() {
    const [library, analysis] = await Promise.all([request("/papers"), request("/analysis")]);
    if (!initializedSelection) {
      library.papers.forEach((paper) => selectedPapers.add(paper.paper_id));
      initializedSelection = true;
    }
    renderPapers(library.papers);
    renderAnalysis(analysis);
  }

  function bindEvents() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".pdf,application/pdf";
    input.multiple = true;
    input.hidden = true;
    document.body.append(input);

    const dropzone = $("#dropzoneArea");
    dropzone?.querySelector("button")?.addEventListener("click", (event) => {
      event.stopPropagation();
      input.click();
    });
    dropzone?.addEventListener("click", (event) => {
      if (!event.target.closest("button")) input.click();
    });
    input.addEventListener("change", () => {
      if (input.files?.length) uploadFiles(input.files);
      input.value = "";
    });
    for (const eventName of ["dragenter", "dragover"]) {
      dropzone?.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropzone.classList.add("bg-surface-container");
      });
    }
    for (const eventName of ["dragleave", "drop"]) {
      dropzone?.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropzone.classList.remove("bg-surface-container");
      });
    }
    dropzone?.addEventListener("drop", (event) => {
      if (event.dataTransfer?.files) uploadFiles(event.dataTransfer.files);
    });

    $("#paperListContainer")?.addEventListener("click", async (event) => {
      const card = event.target.closest(".paper-card");
      if (!card) return;
      if (event.target.closest(".summary-btn")) {
        event.stopPropagation();
        const existing = card.querySelector(".paper-summary");
        if (existing) {
          existing.remove();
          return;
        }
        const summary = document.createElement("div");
        summary.className = "paper-summary mt-3 p-space-sm rounded-lg bg-surface-container-low text-body-sm whitespace-pre-wrap";
        summary.textContent = "Generating evidence-linked summary…";
        card.insertAdjacentElement("afterend", summary);
        try {
          const result = await request(`/papers/${encodeURIComponent(card.dataset.id)}/summary`);
          summary.textContent = result.summary;
          const details = document.createElement("details");
          details.className = "mt-2";
          const heading = document.createElement("summary");
          heading.className = "cursor-pointer text-primary text-[11px]";
          heading.textContent = `Inspect supporting passages (${(result.evidence || []).length})`;
          details.append(heading);
          for (const source of result.evidence || []) {
            const passage = document.createElement("p");
            passage.className = "mt-1 text-[11px]";
            passage.textContent = `[${source.paper}, p.${source.page}] ${source.passage}`;
            details.append(passage);
          }
          summary.append(details);
          for (const check of result.verifications || []) {
            const status = document.createElement("p");
            status.className = "mt-1 text-[11px] text-secondary";
            status.textContent = `${check.status}${check.citation_missing ? " · citation missing" : ""}${check.citation_warning ? " · citation warning" : ""}${check.quotation_warning ? " · quotation warning" : ""}`;
            summary.append(status);
          }
        } catch (error) {
          summary.textContent = `Summary unavailable: ${error.message}`;
        }
        return;
      }
      if (event.target.closest(".delete-btn")) {
        event.stopPropagation();
        if (libraryOperation !== null) {
          notify("Wait for the current library operation to finish.", "error");
          return;
        }
        if (!confirm("Remove this paper and its indexed passages?")) return;
        setLibraryOperation("delete");
        try {
          const result = await request(`/papers/${encodeURIComponent(card.dataset.id)}`, { method: "DELETE" });
          selectedPapers.delete(card.dataset.id);
          renderPapers(result.papers);
          renderAnalysis({});
          notify("Paper removed from the research library.", "success");
        } catch (error) {
          notify(error.message, "error");
        } finally {
          setLibraryOperation(null);
        }
        return;
      }
      if (event.target.closest("label")) return;
      const checkbox = $(".paper-checkbox", card);
      checkbox.checked = !checkbox.checked;
      if (checkbox.checked) selectedPapers.add(card.dataset.id);
      else selectedPapers.delete(card.dataset.id);
      updateSelectionDisplay();
    });
    $("#paperListContainer")?.addEventListener("change", (event) => {
      const checkbox = event.target.closest(".paper-checkbox");
      const card = checkbox?.closest(".paper-card");
      if (!card) return;
      if (checkbox.checked) selectedPapers.add(card.dataset.id);
      else selectedPapers.delete(card.dataset.id);
      updateSelectionDisplay();
    });

    $("#selectAllBtn")?.addEventListener("click", () => {
      $$(".paper-card", $("#paperListContainer")).forEach((card) => selectedPapers.add(card.dataset.id));
      updateSelectionDisplay();
    });
    $("#clearSelectionBtn")?.addEventListener("click", () => {
      selectedPapers.clear();
      updateSelectionDisplay();
    });
    $("#analyzeBtn")?.addEventListener("click", analyze);
    $("#clearQueryBtn")?.addEventListener("click", () => {
      const field = $("#researchQueryInput");
      if (field) {
        field.value = "";
        field.focus();
      }
    });

    $$(".suggestion-chip").forEach((chip) => chip.addEventListener("click", () => {
      const label = chip.textContent.toLowerCase();
      const question = label.includes("methodologies")
        ? "Compare the methods and methodologies used in the selected papers."
        : label.includes("limitations")
          ? "What limitations are reported in the selected papers?"
          : "Compare the datasets and evaluation settings described in the selected papers.";
      const field = $("#researchQueryInput");
      if (field) field.value = question;
    }));

    document.addEventListener("click", async (event) => {
      const review = event.target.closest(".review-action");
      if (review) {
        try {
          const analysis = await request("/analysis");
          const item = (review.dataset.kind === "gap" ? analysis.gaps : analysis.evidence)[Number(review.dataset.index)];
          await request("/reviews", {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ kind: review.dataset.kind, item, status: review.dataset.status }),
          });
          notify(`Review marked ${review.dataset.status}.`, "success");
        } catch (error) {
          notify(error.message, "error");
        }
        return;
      }

      if (event.target.closest("#showDraftBtn")) {
        const panel = ensureDraftPanel();
        panel.hidden = false;
        try {
          await loadDraft();
          panel.scrollIntoView({ behavior: "smooth", block: "start" });
        } catch (error) {
          notify(error.message, "error");
        }
        return;
      }

      if (event.target.closest("#saveDraftBtn")) {
        try {
          await request("/draft", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ markdown: $("#draftEditor")?.value || "" }),
          });
          notify("Draft saved.", "success");
        } catch (error) {
          notify(error.message, "error");
        }
        return;
      }

      const downloadButton = event.target.closest("#downloadMarkdownBtn, #downloadLatexBtn");
      if (downloadButton) {
        const format = downloadButton.id === "downloadLatexBtn" ? "latex" : "markdown";
        try {
          const file = await request(`/draft?format=${format}`);
          saveDownload(file.filename, file.content, format === "latex" ? "application/x-tex" : "text/markdown");
        } catch (error) {
          notify(error.message, "error");
        }
        return;
      }

      const exportButton = event.target.closest("#exportMatrixCsvBtn, #exportAnalysisMarkdownBtn");
      if (exportButton) {
        const format = exportButton.id === "exportMatrixCsvBtn" ? "csv" : "markdown";
        try {
          const file = await request(`/analysis/export?format=${format}`);
          saveDownload(
            format === "csv" ? "researchx-evidence-matrix.csv" : "researchx-analysis.md",
            file,
            format === "csv" ? "text/csv" : "text/markdown",
          );
          notify("Analysis export downloaded.", "success");
        } catch (error) {
          notify(error.message, "error");
        }
        return;
      }

      const nav = event.target.closest("nav a[data-path]");
      if (nav) {
        event.preventDefault();
        const targets = {
          workspace: $("header.fixed"),
          literature: $("#evidenceResults"),
          insights: $("#candidateGapSection"),
          draft: $("#draftPanel"),
        };
        const target = targets[nav.dataset.path];
        if (nav.dataset.path === "draft" && (!target || target.hidden || target.closest("[hidden]"))) {
          notify("Run an analysis to create the editable research draft.");
        } else if (target && !target.closest("[hidden]")) {
          target.scrollIntoView({ behavior: "smooth", block: "start" });
        } else {
          notify("Run an analysis to load evidence and insights.");
        }
      }
    });
  }

  async function init() {
    const query = $("#researchQueryInput");
    if (query) query.value = "";
    $("#paperListContainer")?.replaceChildren();
    setCorpusCount(0);
    $("#synthesisCard")?.setAttribute("hidden", "");
    bindEvents();
    try {
      await request("/health");
      await refresh();
    } catch (error) {
      notify(`Could not connect to the ResearchX API: ${error.message}`, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", init, { once: true });
})();
