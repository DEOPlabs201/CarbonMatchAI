/* CarbonMatchAI — Pure HTML/CSS/JS Frontend */

const state = {
  workspaces: [],
  workspaceId: null,
  workspace: null,
  currentPage: "assessment",
  pollTimer: null,
  assessmentStatus: "idle",
  epds: { corpora: [], selectedHash: "", records: [] },
  epdLoadingStatus: "idle",
  epdModalMode: "create",
  epdEditingId: null,
  reviewFilterUnsavedFirst: true,
  reviewFilterUnsavedOnly: false,
  confirmCallback: null,
  runs: [],
  selectedRun: null,
  charts: { material: null, tier: null },
  epdLoadingPoll: null,
  pagination: {
    revMat: { page: 1, size: 10 },
    revOther: { page: 1, size: 10 },
    resUnresolved: { page: 1, size: 25 },
    resPortions: { page: 1, size: 25 },
    epdLibrary: { page: 1, size: 25 },
    histTimeline: { page: 1, size: 15 },
    histDecisions: { page: 1, size: 15 },
  },
};

const FAILURE_MODE_LABELS = {
  missing_material: "Missing material",
  generic_material: "Generic material",
  no_quantities: "No quantities",
  proxy_element: "Proxy element",
  layer_zero_thickness: "Zero-thickness layer",
  duplicate_elements: "Duplicate elements",
  unit_magnitude_mismatch: "Unit magnitude mismatch",
  missing_spatial_structure: "Missing spatial structure",
};

const FAILURE_MODE_ORDER = [
  "missing_material",
  "generic_material",
  "no_quantities",
  "proxy_element",
  "layer_zero_thickness",
  "duplicate_elements",
  "unit_magnitude_mismatch",
  "missing_spatial_structure",
];

const PAGE_META = {
  assessment: {
    kicker: "WORKFLOW · STEP 1",
    title: "New assessment",
    subtitle: "Upload an IFC building model and run an evidence-backed embodied carbon assessment.",
  },
  review: {
    kicker: "WORKFLOW · STEP 2",
    title: "Review queue",
    subtitle: "Resolve flagged materials, low-confidence EPD analogues, and proxy elements.",
  },
  results: {
    kicker: "WORKFLOW · STEP 3",
    title: "Assessment results",
    subtitle: "Review embodied carbon totals, material breakdowns, and exportable reports.",
  },
  epds: {
    kicker: "REFERENCE DATA",
    title: "EPD Library",
    subtitle: "Browse live Environmental Product Declarations from ÖKOBAUDAT and EPD Australasia.",
  },
  history: {
    kicker: "AUDIT & TELEMETRY",
    title: "Execution history",
    subtitle: "Inspect stage-by-stage execution timelines, AI agent decisions, and token usage.",
  },
};

const TIER_LABELS = {
  1: "Tier 1 · Product EPD",
  2: "Tier 2 · Industry / Generic",
  3: "Tier 3 · Analogue / Estimated",
  4: "Tier 4 · Manual / Fallback",
};

function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function toast(msg, type = "info") {
  const wrap = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

function formatWorkspaceLabel(w) {
  if (!w) return "Select workspace";
  return (w.name && w.name.trim()) || w.ifc_name || `New assessment · ${w.workspace_id.slice(0, 8)}`;
}

function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove("hidden");
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add("hidden");
}

function showConfirmModal({ title, message, confirmText = "Delete", onConfirm }) {
  document.getElementById("confirm-modal-title").textContent = title;
  document.getElementById("confirm-modal-message").textContent = message;
  document.getElementById("confirm-modal-submit").textContent = confirmText;
  state.confirmCallback = onConfirm;
  openModal("confirm-modal");
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const details = Array.isArray(data.details)
      ? ` (${data.details.map((d) => `${(d.loc || []).join(".")}: ${d.msg}`).join("; ")})`
      : "";
    throw new Error((data.error || `Request failed (${res.status})`) + details);
  }
  return data;
}

function renderEmptyCard(containerId, iconName, title, message) {
  const el = document.getElementById(containerId);
  el.classList.remove("hidden");
  el.innerHTML = `
    <div class="empty-card">
      <div class="empty-icon-box"><span class="material-symbols-rounded">${iconName}</span></div>
      <div>
        <div class="empty-title">${esc(title)}</div>
        <div class="empty-msg">${esc(message)}</div>
      </div>
    </div>
  `;
}

function renderPagination(containerId, items, pgKey, label, onRenderSlice) {
  const container = document.getElementById(containerId);
  const total = items.length;
  if (total === 0) {
    container.innerHTML = "";
    onRenderSlice([], 0);
    return;
  }
  const pg = state.pagination[pgKey];
  const totalPages = Math.max(1, Math.ceil(total / pg.size));
  pg.page = Math.min(Math.max(1, pg.page), totalPages);
  const start = (pg.page - 1) * pg.size;
  const end = Math.min(start + pg.size, total);
  const slice = items.slice(start, end);

  const sizes = [10, 15, 25, 50, 100];
  container.innerHTML = `
    <div class="pagination-bar">
      <div class="pg-info">Showing <strong>${start + 1}–${end}</strong> of <strong>${total.toLocaleString()}</strong> ${esc(label)}</div>
      <div class="pg-controls">
        <select class="pg-select" id="${pgKey}-size">
          ${sizes.map((s) => `<option value="${s}" ${s === pg.size ? "selected" : ""}>${s} / page</option>`).join("")}
        </select>
        <button class="pg-btn" id="${pgKey}-prev" ${pg.page <= 1 ? "disabled" : ""}>
          <span class="material-symbols-rounded">chevron_left</span><span>Prev</span>
        </button>
        <span class="pg-indicator">Page ${pg.page} / ${totalPages}</span>
        <button class="pg-btn" id="${pgKey}-next" ${pg.page >= totalPages ? "disabled" : ""}>
          <span>Next</span><span class="material-symbols-rounded">chevron_right</span>
        </button>
      </div>
    </div>
  `;

  document.getElementById(`${pgKey}-size`).addEventListener("change", (e) => {
    pg.size = Number(e.target.value);
    pg.page = 1;
    renderPagination(containerId, items, pgKey, label, onRenderSlice);
  });
  document.getElementById(`${pgKey}-prev`).addEventListener("click", () => {
    if (pg.page > 1) {
      pg.page -= 1;
      renderPagination(containerId, items, pgKey, label, onRenderSlice);
    }
  });
  document.getElementById(`${pgKey}-next`).addEventListener("click", () => {
    if (pg.page < totalPages) {
      pg.page += 1;
      renderPagination(containerId, items, pgKey, label, onRenderSlice);
    }
  });

  onRenderSlice(slice, start);
}

/* Navigation & Header */
function switchPage(page) {
  state.currentPage = page;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.page === page);
  });
  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${page}`);
  });
  updateHeader();

  if (page === "epds" && state.epds.records.length === 0) {
    loadEpds();
  } else if (page === "history") {
    loadRuns();
  } else if (page === "results") {
    renderResultsView();
  } else if (page === "review") {
    renderReviewView();
  }
}

function updateHeader() {
  const meta = PAGE_META[state.currentPage];
  document.getElementById("header-kicker").textContent = meta.kicker;
  document.getElementById("header-title").textContent = meta.title;
  document.getElementById("header-subtitle").textContent = meta.subtitle;

  const badgeEl = document.getElementById("header-badge");
  const ws = state.workspace;
  if (state.currentPage === "assessment") {
    badgeEl.textContent = ws ? formatWorkspaceLabel(ws) : "Workspace";
  } else if (state.currentPage === "review") {
    const openCount = ws
      ? Object.keys(ws.pending_reviews || {}).length + (ws.proxy_review_targets || []).length
      : 0;
    badgeEl.textContent = openCount ? `${openCount} open item(s)` : "All clear";
  } else if (state.currentPage === "results") {
    const gwp = ws?.summary?.total_gwp_kgco2e;
    badgeEl.textContent = gwp != null ? `${Number(gwp).toLocaleString(undefined, { maximumFractionDigits: 1 })} kgCO2e` : "Pending";
  } else if (state.currentPage === "epds") {
    badgeEl.textContent = "Public EPD Sources";
  } else {
    badgeEl.textContent = "SQLite Audit Log";
  }
}

/* Workspaces */
function renderWorkspaceDropdown() {
  const labelEl = document.getElementById("ws-dropdown-label");
  const menuEl = document.getElementById("ws-dropdown-menu");
  const dropdown = document.getElementById("ws-dropdown");
  const current = state.workspaces.find((w) => w.workspace_id === state.workspaceId);
  labelEl.textContent = formatWorkspaceLabel(current);

  const isRunning = Boolean(state.workspace?.is_running);
  const delBtn = document.getElementById("delete-workspace-btn");
  const renBtn = document.getElementById("rename-workspace-btn");
  if (delBtn) delBtn.disabled = !current || isRunning;
  if (renBtn) renBtn.disabled = !current;

  menuEl.innerHTML = state.workspaces
    .map((w) => {
      const label = formatWorkspaceLabel(w);
      const isActive = w.workspace_id === state.workspaceId;
      return `
        <button type="button" class="ws-dropdown-item ${isActive ? "active" : ""}" data-ws-id="${esc(w.workspace_id)}">
          <span class="ws-dropdown-item-text">${esc(label)}</span>
          ${isActive ? '<span class="material-symbols-rounded ws-dropdown-check">check</span>' : ""}
        </button>
      `;
    })
    .join("");

  menuEl.querySelectorAll(".ws-dropdown-item").forEach((item) => {
    item.addEventListener("click", async () => {
      dropdown.classList.remove("open");
      menuEl.classList.add("hidden");
      await selectWorkspace(item.dataset.wsId);
      renderWorkspaceDropdown();
    });
  });
}

function openRenameWorkspaceModal() {
  if (!state.workspace) return;
  const input = document.getElementById("ws-rename-input");
  const errEl = document.getElementById("ws-rename-error");
  errEl.classList.add("hidden");
  errEl.textContent = "";
  input.value = state.workspace.name || state.workspace.ifc_name || "";
  openModal("workspace-rename-modal");
  setTimeout(() => {
    input.focus();
    input.select();
  }, 40);
}

async function submitRenameWorkspace(e) {
  e.preventDefault();
  if (!state.workspaceId) return;
  const input = document.getElementById("ws-rename-input");
  const errEl = document.getElementById("ws-rename-error");
  const name = input.value.trim();
  if (!name) {
    errEl.textContent = "Workspace name is required.";
    errEl.classList.remove("hidden");
    return;
  }
  try {
    const updated = await api(`/api/workspaces/${state.workspaceId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    state.workspace = updated;
    const idx = state.workspaces.findIndex((w) => w.workspace_id === state.workspaceId);
    if (idx !== -1) state.workspaces[idx].name = updated.name;
    closeModal("workspace-rename-modal");
    renderWorkspaceDropdown();
    updateHeader();
    toast(`Renamed workspace to "${updated.name}"`, "success");
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  }
}

function requestDeleteWorkspace() {
  if (!state.workspace) return;
  const label = formatWorkspaceLabel(state.workspace);
  showConfirmModal({
    title: "Delete workspace",
    message: `Are you sure you want to permanently delete "${label}"? This removes its IFC input, review decisions, and execution history.`,
    confirmText: "Delete workspace",
    onConfirm: async () => {
      try {
        await api(`/api/workspaces/${state.workspaceId}`, { method: "DELETE" });
        closeModal("confirm-modal");
        toast(`Deleted workspace "${label}"`, "success");
        await loadWorkspaces();
      } catch (err) {
        closeModal("confirm-modal");
        toast(err.message, "error");
      }
    },
  });
}

async function loadWorkspaces(preferredId = null) {
  const data = await api("/api/workspaces");
  state.workspaces = data.workspaces || [];

  const urlWs = new URLSearchParams(window.location.search).get("workspace");
  const targetId =
    preferredId ||
    (urlWs && state.workspaces.some((w) => w.workspace_id === urlWs) ? urlWs : null) ||
    state.workspaces[0]?.workspace_id;

  if (targetId) {
    await selectWorkspace(targetId);
    renderWorkspaceDropdown();
  }
}

async function selectWorkspace(workspaceId) {
  stopPolling();
  state.workspaceId = workspaceId;
  const url = new URL(window.location.href);
  url.searchParams.set("workspace", workspaceId);
  window.history.replaceState({}, "", url);

  const ws = await api(`/api/workspaces/${workspaceId}`);
  state.workspace = ws;
  state.assessmentStatus = ws.is_running ? "running" : (ws.run_status || "idle");
  renderAll();
  if (ws.is_running) {
    startPolling();
  }
}

async function createWorkspace() {
  try {
    const ws = await api("/api/workspaces", { method: "POST" });
    await loadWorkspaces(ws.workspace_id);
    switchPage("assessment");
    toast("Created new workspace", "success");
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderAll() {
  updateHeader();
  updateNavBadge();
  renderAssessmentView();
  if (state.currentPage === "review") renderReviewView();
  if (state.currentPage === "results") renderResultsView();
  if (state.currentPage === "history") loadRuns();
}

function updateNavBadge() {
  const ws = state.workspace;
  const badge = document.getElementById("nav-review-badge");
  const openCount = ws
    ? Object.keys(ws.pending_reviews || {}).length + (ws.proxy_review_targets || []).length
    : 0;
  badge.textContent = openCount;
  badge.classList.toggle("hidden", openCount === 0);
}

/* Assessment View */
function renderAssessmentView() {
  const ws = state.workspace;
  if (!ws) return;

  const hasIfc = ws.has_ifc;
  const summary = ws.summary;
  const openReviews =
    Object.keys(ws.pending_reviews || {}).length + (ws.proxy_review_targets || []).length;
  const hasGwp = summary && summary.total_gwp_kgco2e != null;

  const s1 = summary ? "done" : hasIfc ? "active" : "";
  const s2 = summary && openReviews === 0 ? "done" : openReviews > 0 ? "active" : "";
  const s3 = hasGwp ? "done" : summary ? "active" : "";

  const steps = [
    ["1", "Upload & Run", "IFC model & AI matching", s1],
    ["2", "Human Review", openReviews ? `${openReviews} open item(s)` : "Verify flagged items", s2],
    ["3", "Carbon Results", hasGwp ? `${Number(summary.total_gwp_kgco2e).toLocaleString(undefined, { maximumFractionDigits: 1 })} kgCO2e` : "Breakdown & export", s3],
  ];
  document.getElementById("workflow-stepper").innerHTML = steps
    .map(([num, title, sub, cls]) => `
      <div class="step-card ${cls}">
        <div class="step-num">${cls === "done" ? "✓" : num}</div>
        <div>
          <div class="step-title">${esc(title)}</div>
          <div class="step-sub">${esc(sub)}</div>
        </div>
      </div>
    `)
    .join("");

  const ifcBox = document.getElementById("ifc-loaded-box");
  if (hasIfc) {
    ifcBox.innerHTML = `
      <div class="alert-banner alert-success m-0">
        <span>Loaded: <strong>${esc(ws.ifc_name)}</strong> (${formatBytes(ws.ifc_size_bytes)})</span>
      </div>
    `;
  } else {
    renderEmptyCard("ifc-loaded-box", "view_in_ar", "No IFC model loaded", "Upload a .ifc building model above to begin your embodied carbon assessment.");
  }

  const readyIfc = document.getElementById("ready-ifc-badge");
  readyIfc.className = `pill ${hasIfc ? "pill-success" : "pill-warning"}`;
  readyIfc.textContent = hasIfc ? "Ready" : "Required";

  const readyEpd = document.getElementById("ready-epd-badge");
  readyEpd.className = `pill ${ws.epd_count ? "pill-info" : "pill-neutral"}`;
  readyEpd.textContent = ws.epd_count ? `${ws.epd_count} records` : "Empty";

  const readyRev = document.getElementById("ready-review-badge");
  readyRev.className = `pill ${openReviews ? "pill-warning" : "pill-neutral"}`;
  readyRev.textContent = openReviews ? `${openReviews} pending` : "None";

  renderIfcValidations(ws);
  renderResolutionAndFailureModes(ws);
  syncAssessmentControls();

  const banner = document.getElementById("assessment-status-banner");
  const isActiveJob = ws.is_running || state.assessmentStatus === "running" || state.assessmentStatus === "paused";
  if (ws.run_status === "stopped" && !isActiveJob) {
    banner.className = "alert-banner alert-warning";
    banner.innerHTML = `<span>Assessment was stopped by user. Click <strong>Start assessment</strong> to run again.</span>`;
  } else if ((ws.last_error || ws.run_status === "error") && !isActiveJob) {
    banner.className = "alert-banner alert-error";
    banner.innerHTML = `<span>${esc(ws.last_error || "Assessment failed. Check Execution history for details.")}</span>`;
  } else if (hasGwp && !isActiveJob) {
    banner.className = "alert-banner alert-success";
    banner.innerHTML = `
      <span>Assessment complete — Total GWP: <strong>${Number(summary.total_gwp_kgco2e).toLocaleString(undefined, { maximumFractionDigits: 3 })} kgCO2e</strong> across ${summary.total_portions} portions.</span>
      <button class="btn-secondary" onclick="switchPage('results')">Open Results →</button>
    `;
  } else if (summary && openReviews > 0 && !isActiveJob) {
    banner.className = "alert-banner alert-warning";
    banner.innerHTML = `
      <span>Assessment paused for human review: <strong>${openReviews} item(s)</strong> require confirmation before GWP is released.</span>
      <button class="btn-secondary" onclick="switchPage('review')">Open Review queue →</button>
    `;
  } else {
    banner.className = "hidden";
    banner.innerHTML = "";
  }

  document.getElementById("live-job-card").classList.toggle("hidden", !isActiveJob);

  const recentWrap = document.getElementById("recent-execution-wrap");
  if (ws.events && ws.events.length && !isActiveJob) {
    const last = ws.events[ws.events.length - 1];
    recentWrap.classList.remove("hidden");
    document.getElementById("recent-execution-body").innerHTML = renderEventCard(last);
  } else {
    recentWrap.classList.add("hidden");
  }
}

function renderIfcValidations(ws) {
  const box = document.getElementById("ifc-validations-box");
  if (!box) return;
  const summary = ws?.summary;
  const steps = summary?.intake_steps || [];
  const passed = ws?.passed_validations?.length
    ? ws.passed_validations
    : steps.filter((s) => String(s.status || "").toLowerCase() === "pass");

  if (!summary || (steps.length === 0 && passed.length === 0)) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }

  const vs = ws.validation_summary || {};
  const total = vs.total ?? steps.length;
  const passedCount = vs.passed ?? passed.length;
  const warnedCount = vs.warned ?? steps.filter((s) => String(s.status || "").toLowerCase() === "warn").length;
  const failedCount = vs.failed ?? steps.filter((s) => String(s.status || "").toLowerCase() === "fail").length;

  const badgeClass = failedCount > 0 ? "pill-error" : warnedCount > 0 ? "pill-warning" : "pill-success";
  const badgeText = failedCount > 0
    ? `${passedCount}/${total} passed · ${failedCount} failed`
    : warnedCount > 0
      ? `${passedCount}/${total} passed · ${warnedCount} warned`
      : `${passedCount}/${total} passed`;

  const displaySteps = steps.length ? steps : passed;
  box.classList.remove("hidden");
  box.innerHTML = `
    <div class="validation-header">
      <span class="validation-title">IFC parsing validations</span>
      <span class="pill ${badgeClass}">${esc(badgeText)}</span>
    </div>
    <div class="validation-list">
      ${displaySteps.map((s) => {
        const st = String(s.status || "pass").toLowerCase();
        const itemCls = st === "fail" ? "fail" : st === "warn" ? "warn" : "pass";
        const pillCls = st === "fail" ? "pill-error" : st === "warn" ? "pill-warning" : "pill-success";
        const pillTxt = st === "fail" ? "Failed" : st === "warn" ? "Warn" : "Passed";
        return `
          <div class="validation-item ${itemCls}">
            <div class="validation-item-left">
              <span class="validation-step-num">${esc(s.step ?? "✓")}</span>
              <div>
                <div class="validation-item-name">${esc(s.name || `Step ${s.step ?? ""}`)}</div>
                <div class="validation-item-detail">${esc(s.detail || "")}</div>
              </div>
            </div>
            <span class="pill ${pillCls}">${pillTxt}</span>
          </div>
        `;
      }).join("")}
    </div>
  `;
}

function renderResolutionAndFailureModes(ws) {
  const box = document.getElementById("material-resolution-box");
  if (!box) return;
  const summary = ws?.summary;
  if (!summary) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }

  const resolvedCount = ws.resolved_material_count ?? summary.resolved_material_count ?? 0;
  const unresolvedCount = ws.unresolved_material_count ?? summary.unresolved_material_count ?? 0;
  const fm = ws.failure_modes || summary.failure_modes || {};
  const fmTotal = Object.values(fm).reduce((acc, v) => acc + Number(v || 0), 0);

  box.classList.remove("hidden");
  box.innerHTML = `
    <div>
      <div class="resolution-section-title">Material resolution</div>
      <div class="resolution-counts-grid">
        <div class="resolution-stat resolved">
          <span>Resolved</span>
          <span class="pill pill-success">${resolvedCount}</span>
        </div>
        <div class="resolution-stat unresolved">
          <span>Unresolved</span>
          <span class="pill ${unresolvedCount > 0 ? "pill-warning" : "pill-neutral"}">${unresolvedCount}</span>
        </div>
      </div>
    </div>
    <div>
      <div class="failure-modes-header">
        <span class="resolution-section-title m-0">Failure modes (8 categories)</span>
        <span class="pill ${fmTotal > 0 ? "pill-warning" : "pill-success"}">${fmTotal} total</span>
      </div>
      <div class="failure-modes-grid">
        ${FAILURE_MODE_ORDER.map((key) => {
          const count = Number(fm[key] || 0);
          const label = FAILURE_MODE_LABELS[key] || key.replace(/_/g, " ");
          return `
            <div class="failure-mode-chip ${count > 0 ? "has-issues" : ""}">
              <span>${esc(label)}</span>
              <span class="failure-mode-count">${count}</span>
            </div>
          `;
        }).join("")}
      </div>
    </div>
  `;
}

function syncAssessmentControls() {
  const ws = state.workspace;
  const hasIfc = Boolean(ws?.has_ifc);
  const st = state.assessmentStatus;
  const isRunning = st === "running";
  const isPaused = st === "paused";

  const startBtn = document.getElementById("start-assessment-btn");
  const pauseBtn = document.getElementById("pause-assessment-btn");
  const stopBtn = document.getElementById("stop-assessment-btn");
  const livePauseBtn = document.getElementById("live-pause-btn");
  const liveResumeBtn = document.getElementById("live-resume-btn");
  const liveStopBtn = document.getElementById("live-stop-btn");
  const liveDot = document.getElementById("live-dot");
  const liveKicker = document.getElementById("live-job-kicker");
  const liveFill = document.getElementById("live-progress-fill");
  const delWsBtn = document.getElementById("delete-workspace-btn");

  if (startBtn) {
    startBtn.disabled = !hasIfc || isRunning;
    const icon = startBtn.querySelector(".material-symbols-rounded");
    const txt = startBtn.querySelector("span:last-child");
    if (isPaused) {
      if (icon) icon.textContent = "play_arrow";
      if (txt) txt.textContent = "Resume";
    } else if (isRunning) {
      if (icon) icon.textContent = "hourglass_top";
      if (txt) txt.textContent = "Running...";
    } else {
      if (icon) icon.textContent = "play_arrow";
      if (txt) txt.textContent = "Start assessment";
    }
  }
  if (pauseBtn) pauseBtn.disabled = !isRunning;
  if (stopBtn) stopBtn.disabled = !(isRunning || isPaused);

  if (livePauseBtn) livePauseBtn.classList.toggle("hidden", !isRunning);
  if (liveResumeBtn) liveResumeBtn.classList.toggle("hidden", !isPaused);
  if (liveStopBtn) liveStopBtn.disabled = !(isRunning || isPaused);
  if (liveDot) liveDot.classList.toggle("paused", isPaused);
  if (liveFill) liveFill.classList.toggle("paused", isPaused);
  if (liveKicker) {
    liveKicker.classList.toggle("paused", isPaused);
    liveKicker.textContent = isPaused ? "Live Assessment Paused" : "Live Assessment Running";
  }
  if (delWsBtn) delWsBtn.disabled = !ws || isRunning || isPaused;
}

function renderEventCard(ev) {
  const phase = (ev.phase || "").toLowerCase();
  const cls = phase === "started" ? "started" : phase === "blocked" ? "blocked" : "";
  const pillCls = phase === "started" ? "pill-warning" : phase === "blocked" ? "pill-error" : "pill-success";
  return `
    <div class="event-card ${cls}">
      <span class="pill ${pillCls}">${esc(phase || "event")}</span>
      <div style="flex:1;min-width:0;">
        <div style="font-size:13.5px;font-weight:700;color:#0F172A;">${esc(ev.stage)} <span style="font-weight:400;color:#475569;">— ${esc(ev.detail)}</span></div>
        <div style="font-size:11.5px;color:#64748B;margin-top:2px;">${esc(ev.time || "")} ${ev.model ? `· ${esc(ev.model)}` : ""}</div>
      </div>
    </div>
  `;
}

async function uploadIfcFile(file) {
  if (!file || !state.workspaceId) return;
  const form = new FormData();
  form.append("file", file);
  try {
    const ws = await api(`/api/workspaces/${state.workspaceId}/ifc`, {
      method: "POST",
      body: form,
    });
    state.workspace = ws;
    await loadWorkspaces(state.workspaceId);
    toast(`Loaded ${ws.ifc_name}`, "success");
  } catch (err) {
    toast(err.message, "error");
  }
}

async function startAssessment() {
  if (!state.workspaceId) return;
  if (state.assessmentStatus === "paused") {
    await resumeAssessment();
    return;
  }
  try {
    await api(`/api/workspaces/${state.workspaceId}/assess`, { method: "POST" });
    state.workspace.is_running = true;
    state.assessmentStatus = "running";
    document.getElementById("live-pct-badge").textContent = "4%";
    document.getElementById("live-progress-fill").style.width = "4%";
    document.getElementById("live-progress-text").textContent = "Starting assessment...";
    document.getElementById("live-latest-event").innerHTML = "";
    document.getElementById("live-agent-console").classList.add("hidden");
    renderAssessmentView();
    startPolling();
  } catch (err) {
    toast(err.message, "error");
    pollStatus();
  }
}

async function pauseAssessment() {
  if (!state.workspaceId) return;
  try {
    await api(`/api/workspaces/${state.workspaceId}/assess/pause`, { method: "POST" });
    state.assessmentStatus = "paused";
    syncAssessmentControls();
    toast("Assessment paused", "info");
  } catch (err) {
    toast(err.message, "error");
    pollStatus();
  }
}

async function resumeAssessment() {
  if (!state.workspaceId) return;
  try {
    await api(`/api/workspaces/${state.workspaceId}/assess/resume`, { method: "POST" });
    state.assessmentStatus = "running";
    syncAssessmentControls();
    toast("Assessment resumed", "success");
    if (!state.pollTimer) startPolling();
  } catch (err) {
    toast(err.message, "error");
    pollStatus();
  }
}

async function stopAssessment() {
  if (!state.workspaceId) return;
  try {
    await api(`/api/workspaces/${state.workspaceId}/assess/stop`, { method: "POST" });
    toast("Stopping assessment...", "info");
  } catch (err) {
    toast(err.message, "error");
    pollStatus();
  }
}

function startPolling() {
  stopPolling();
  pollStatus();
  state.pollTimer = setInterval(pollStatus, 500);
}

function stopPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

async function pollStatus() {
  if (!state.workspaceId) return;
  try {
    const st = await api(`/api/workspaces/${state.workspaceId}/status`);
    if (st.status === "running" || st.status === "paused") {
      state.assessmentStatus = st.status;
      document.getElementById("live-job-card").classList.remove("hidden");
      document.getElementById("live-pct-badge").textContent = `${Math.round(st.pct)}%`;
      document.getElementById("live-progress-text").textContent =
        st.progress_text || (st.status === "paused" ? "Assessment paused" : "Running...");
      document.getElementById("live-progress-fill").style.width = `${st.pct}%`;
      syncAssessmentControls();

      if (st.events && st.events.length) {
        document.getElementById("live-latest-event").innerHTML = renderEventCard(st.events[st.events.length - 1]);
      }
      const consoleEl = document.getElementById("live-agent-console");
      if (st.active_agent) {
        consoleEl.classList.remove("hidden");
        document.getElementById("live-agent-badge").textContent = `${st.active_is_llm ? "Agent" : "Stage"}: ${st.active_agent}`;
        document.getElementById("live-agent-kind").textContent = st.thinking_text ? "Thinking" : st.stream_text ? "Streaming output" : "Processing";
        document.getElementById("live-model-badge").textContent = st.active_model || "";
        document.getElementById("live-agent-body").textContent = st.thinking_text || st.stream_text || "Waiting for response...";
      } else {
        consoleEl.classList.add("hidden");
      }
    } else {
      stopPolling();
      state.assessmentStatus = st.status || "idle";
      await selectWorkspace(state.workspaceId);
      if (st.status === "completed") toast("Assessment complete!", "success");
      else if (st.status === "stopped") toast("Assessment stopped", "info");
      else if (st.status === "error") toast(st.error || "Assessment failed", "error");
    }
  } catch {
    stopPolling();
  }
}

/* Review Queue */
function renderReviewView() {
  const ws = state.workspace;
  const emptyEl = document.getElementById("review-empty");
  const contentEl = document.getElementById("review-content");
  if (!ws) return;

  const pendingEntries = Object.entries(ws.pending_reviews || {});
  const proxyTargets = ws.proxy_review_targets || [];
  if (pendingEntries.length === 0 && proxyTargets.length === 0) {
    contentEl.classList.add("hidden");
    if (ws.summary && ws.summary.total_gwp_kgco2e != null) {
      emptyEl.classList.remove("hidden");
      emptyEl.innerHTML = `
        <div class="alert-banner alert-success">
          <span>No open review items. GWP calculation is complete.</span>
          <button class="btn-primary" onclick="switchPage('results')">View assessment results →</button>
        </div>
      `;
    } else {
      renderEmptyCard("review-empty", "fact_check", "Review queue is empty", "Run an assessment to populate flagged materials, analogues, and proxy elements for review.");
    }
    return;
  }

  emptyEl.classList.add("hidden");
  contentEl.classList.remove("hidden");

  const answers = ws.review_answers || {};
  const approvedProxies = new Set(ws.approved_proxy_targets || []);
  const savedPending = pendingEntries.filter(([k]) => k in answers).length;
  const savedProxy = proxyTargets.filter((t) => approvedProxies.has(t)).length;
  const totalOpen = pendingEntries.length + proxyTargets.length;
  const totalSaved = savedPending + savedProxy;

  document.getElementById("rev-kpi-open").textContent = totalOpen;
  document.getElementById("rev-kpi-saved").textContent = totalSaved;
  document.getElementById("rev-kpi-rem").textContent = totalOpen - totalSaved;
  document.getElementById("rev-kpi-proxy").textContent = proxyTargets.length;

  const remainingCount = totalOpen - totalSaved;
  const allSaved = remainingCount === 0;

  const unsavedPill = document.getElementById("review-unsaved-count-pill");
  if (unsavedPill) {
    unsavedPill.textContent = remainingCount;
    unsavedPill.className = `pill ${allSaved ? "pill-neutral" : "pill-warning"}`;
  }
  const unsavedFirstBtn = document.getElementById("review-unsaved-first-btn");
  if (unsavedFirstBtn) {
    unsavedFirstBtn.disabled = allSaved;
    unsavedFirstBtn.classList.toggle("active", !allSaved && state.reviewFilterUnsavedFirst);
    unsavedFirstBtn.setAttribute("aria-pressed", String(!allSaved && state.reviewFilterUnsavedFirst));
  }
  const unsavedOnlyBtn = document.getElementById("review-unsaved-only-btn");
  if (unsavedOnlyBtn) {
    unsavedOnlyBtn.disabled = allSaved;
    if (allSaved) state.reviewFilterUnsavedOnly = false;
    unsavedOnlyBtn.classList.toggle("active", !allSaved && state.reviewFilterUnsavedOnly);
    unsavedOnlyBtn.setAttribute("aria-pressed", String(!allSaved && state.reviewFilterUnsavedOnly));
  }

  let materialItems = pendingEntries.filter(([, req]) => req.kind === "material_class");
  let otherItems = pendingEntries.filter(([, req]) => req.kind !== "material_class");
  let displayedProxies = [...proxyTargets];

  if (state.reviewFilterUnsavedOnly) {
    materialItems = materialItems.filter(([k]) => !(k in answers));
    otherItems = otherItems.filter(([k]) => !(k in answers));
    displayedProxies = displayedProxies.filter((t) => !approvedProxies.has(t));
  }

  if (state.reviewFilterUnsavedFirst) {
    materialItems.sort(([ka], [kb]) => Number(ka in answers) - Number(kb in answers) || ka.localeCompare(kb));
    otherItems.sort(([ka], [kb]) => Number(ka in answers) - Number(kb in answers) || ka.localeCompare(kb));
    displayedProxies.sort((ta, tb) => Number(approvedProxies.has(ta)) - Number(approvedProxies.has(tb)) || ta.localeCompare(tb));
  }

  document.getElementById("rev-mat-count").textContent = materialItems.length;
  document.getElementById("rev-other-count").textContent = otherItems.length + displayedProxies.length;

  // Auto-select "EPD, Factor & Proxy" when there are no material items left
  if (materialItems.length === 0 && (otherItems.length + displayedProxies.length) > 0) {
    document.querySelectorAll("#review-tabs .tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === "rev-tab-other");
    });
    document.getElementById("rev-tab-material").classList.remove("active");
    document.getElementById("rev-tab-other").classList.add("active");
  }

  const portionsMap = {};
  (ws.summary?.portions || []).forEach((p) => {
    portionsMap[`${p.global_id}#${p.portion_index}`] = p;
  });

  renderPagination("rev-mat-pagination", materialItems, "revMat", "material items", (slice) => {
    const list = document.getElementById("rev-mat-list");
    list.innerHTML = slice.length
      ? slice.map(([key, req]) => renderReviewCard(key, req, portionsMap, answers)).join("")
      : `<div class="card-note">${state.reviewFilterUnsavedOnly ? "No unsaved material classification items remain." : "No material classification items require review."}</div>`;
    bindReviewForms(list);
  });

  renderPagination("rev-other-pagination", otherItems, "revOther", "factor items", (slice) => {
    const list = document.getElementById("rev-other-list");
    list.innerHTML = slice.length
      ? slice.map(([key, req]) => renderReviewCard(key, req, portionsMap, answers)).join("")
      : `<div class="card-note">${state.reviewFilterUnsavedOnly ? "No unsaved factor items remain." : ""}</div>`;
    bindReviewForms(list);
  });

  const proxyList = document.getElementById("rev-proxy-list");
  proxyList.innerHTML = displayedProxies
    .map((target) => {
      const p = portionsMap[target];
      if (!p) return "";
      const approved = approvedProxies.has(target);
      return `
        <div class="card">
          <div class="review-card-top">
            <div><strong>${esc(p.name || p.ifc_class)}</strong> · ${esc(p.resolved_material)}</div>
            <span class="pill ${approved ? "pill-success" : "pill-warning"}">${approved ? "Approved" : "Proxy review"}</span>
          </div>
          <div class="review-form-row">
            <button class="btn-secondary approve-proxy-btn" data-target="${esc(target)}">
              ${approved ? "Approved" : "Approve proxy element"}
            </button>
          </div>
        </div>
      `;
    })
    .join("");

  proxyList.querySelectorAll(".approve-proxy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        state.workspace = await api(`/api/workspaces/${state.workspaceId}/reviews`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "approve_proxy", target: btn.dataset.target }),
        });
        renderReviewView();
        updateNavBadge();
        toast("Proxy approval saved", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });
}

const IFC_TYPE_LABELS = {
  IfcWall: "Wall",
  IfcWallStandardCase: "Wall",
  IfcCurtainWall: "Curtain Wall",
  IfcWindow: "Window",
  IfcDoor: "Door",
  IfcSlab: "Slab / Floor",
  IfcRoof: "Roof",
  IfcBeam: "Beam",
  IfcColumn: "Column",
  IfcMember: "Structural Member",
  IfcPlate: "Plate / Panel",
  IfcStair: "Stair",
  IfcStairFlight: "Stair",
  IfcRailing: "Railing",
  IfcCovering: "Covering / Finish",
  IfcFooting: "Foundation / Footing",
  IfcPile: "Pile",
  IfcRamp: "Ramp",
  IfcRampFlight: "Ramp",
  IfcBuildingElementProxy: "Proxy Element",
};

function formatIfcType(ifcClass) {
  if (!ifcClass) return "";
  if (IFC_TYPE_LABELS[ifcClass]) return IFC_TYPE_LABELS[ifcClass];
  const stripped = ifcClass.startsWith("Ifc") ? ifcClass.slice(3) : ifcClass;
  return stripped.replace(/(?<!^)([A-Z])/g, " $1");
}

function formatPortionHeading(portion) {
  const typeLabel = formatIfcType(portion.ifc_class);
  const name = portion.name;
  const base = name && name !== typeLabel ? `${typeLabel} · ${name}` : (typeLabel || name || "");
  return portion.container ? `${base} (${portion.container})` : base;
}

function renderReviewCard(key, req, portionsMap, answers) {
  const portion = portionsMap[req.target];
  const heading = portion ? formatPortionHeading(portion) : (req.display_label || req.target);
  const existing = answers[key];
  const isSaved = key in answers;
  const confBadge = req.confidence != null ? `<span class="pill pill-neutral">Conf ${Math.round(req.confidence * 100)}%</span>` : "";
  const statusBadge = `<span class="pill ${isSaved ? "pill-success" : "pill-warning"}">${isSaved ? "Saved" : "Needs decision"}</span>`;

  let controls = "";
  if (req.kind === "material_class") {
    const val = existing?.value ?? req.suggested_value ?? "";
    controls = `
      <div class="review-form-row">
        <input type="text" class="input-field rev-input" value="${esc(val)}" placeholder="Enter material class..." />
        <button type="submit" class="btn-primary">Save</button>
      </div>
    `;
  } else if (req.kind === "analogue_epds") {
    const candidates = req.candidates || [];
    const selectedSet = new Set((existing?.value || req.suggested_value || "").split(",").map((s) => s.trim()).filter(Boolean));
    controls = candidates.length
      ? `
        <div class="review-form-row">
          <select multiple class="input-field rev-epd-select" style="height:110px;padding:6px;">
            ${candidates.map((c) => `<option value="${esc(c.epd_id)}" ${selectedSet.has(c.epd_id) ? "selected" : ""}>${esc(c.epd_id)} — ${esc(c.name)} (${c.gwp_total} / ${esc(c.declared_unit)})</option>`).join("")}
          </select>
          <button type="submit" class="btn-primary">Save</button>
        </div>
      `
      : `<div class="card-note">No admissible EPD candidates available.</div>`;
  } else {
    const units = req.available_units || [];
    if (!units.length) {
      controls = `<div class="card-note">No usable IFC quantity is available for a manual factor.</div>`;
    } else {
      const val = existing?.value ?? 0;
      const unit = existing?.unit ?? units[0];
      const src = existing?.source ?? "";
      controls = `
        <div class="review-form-row">
          <select class="input-field rev-unit">${units.map((u) => `<option value="${esc(u)}" ${u === unit ? "selected" : ""}>${esc(u)}</option>`).join("")}</select>
          <input type="number" step="any" class="input-field rev-factor" value="${esc(val)}" placeholder="GWP value" />
          <input type="text" class="input-field rev-source" value="${esc(src)}" placeholder="Source (optional)" />
          <button type="submit" class="btn-primary">Save</button>
        </div>
      `;
    }
  }

  return `
    <form class="card review-form" data-key="${esc(key)}" data-kind="${esc(req.kind)}">
      <div class="review-card-top">
        <div><strong>${esc(heading)}</strong> <span style="color:#64748B;font-size:13px;">· ${esc(req.kind.replace(/_/g, " "))}</span></div>
        <div class="badge-row">${confBadge}${statusBadge}</div>
      </div>
      <div class="card-note m-0">${esc(req.reason)}</div>
      ${controls}
    </form>
  `;
}

function bindReviewForms(container) {
  container.querySelectorAll(".review-form").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const key = form.dataset.key;
      const kind = form.dataset.kind;
      const body = { key, kind };

      if (kind === "material_class") {
        body.value = form.querySelector(".rev-input").value;
      } else if (kind === "analogue_epds") {
        const sel = form.querySelector(".rev-epd-select");
        body.selected = Array.from(sel.selectedOptions).map((o) => o.value);
      } else {
        body.unit = form.querySelector(".rev-unit").value;
        body.value = form.querySelector(".rev-factor").value;
        body.source = form.querySelector(".rev-source").value;
      }

      try {
        state.workspace = await api(`/api/workspaces/${state.workspaceId}/reviews`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        renderReviewView();
        updateNavBadge();
        toast("Decision saved", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });
}

/* Results View */
function renderResultsView() {
  const ws = state.workspace;
  const emptyEl = document.getElementById("results-empty");
  const unresEl = document.getElementById("results-unresolved");
  const contentEl = document.getElementById("results-content");
  const summary = ws?.summary;

  if (!summary) {
    contentEl.classList.add("hidden");
    unresEl.classList.add("hidden");
    renderEmptyCard("results-empty", "bar_chart", "No assessment results yet", "Upload an IFC model and run an assessment to view embodied carbon breakdowns and exports.");
    return;
  }

  emptyEl.classList.add("hidden");
  if (summary.total_gwp_kgco2e == null) {
    contentEl.classList.add("hidden");
    unresEl.classList.remove("hidden");
    unresEl.innerHTML = `
      <div class="alert-banner alert-warning">
        <span>GWP has not been calculated. Resolve the open material and factor reviews first; no partial GWP values are shown.</span>
        <button class="btn-primary" onclick="switchPage('review')">Go to Review queue →</button>
      </div>
      <div id="res-unres-pagination"></div>
      <div id="res-unres-table" class="table-wrap card p-0"></div>
    `;
    renderPagination("res-unres-pagination", summary.portions || [], "resUnresolved", "portions", (slice) => {
      document.getElementById("res-unres-table").innerHTML = buildTable(
        ["Element", "IFC Class", "Portion", "Material", "Quantity", "Factor status", "Review flag"],
        slice.map((p) => [
          p.name || p.global_id,
          p.ifc_class,
          p.portion_index,
          p.resolved_material,
          p.quantity_display,
          p.assigned_factor ? "Resolved" : "Needs review",
          p.flag_reason || "",
        ])
      );
    });
    return;
  }

  unresEl.classList.add("hidden");
  contentEl.classList.remove("hidden");

  const totalGwp = Number(summary.total_gwp_kgco2e);
  const hits = summary.cache_stats?.hits || 0;
  const misses = summary.cache_stats?.misses || 0;
  const cacheTotal = hits + misses;
  const hitRate = cacheTotal ? Math.round((hits / cacheTotal) * 100) : 0;

  document.getElementById("res-kpi-gwp").textContent = totalGwp.toLocaleString(undefined, { maximumFractionDigits: 3 });
  document.getElementById("res-kpi-tco2e").textContent = `${(totalGwp / 1000).toLocaleString(undefined, { maximumFractionDigits: 2 })} tCO2e`;
  document.getElementById("res-kpi-elems").textContent = `${summary.total_elements} / ${summary.total_portions}`;
  document.getElementById("res-kpi-epds").textContent = `${summary.epd_record_count} records`;
  document.getElementById("res-kpi-schema").textContent = summary.schema_version;
  document.getElementById("res-kpi-cost").textContent = `$${Number(summary.total_cost_usd || 0).toFixed(4)}`;
  document.getElementById("res-kpi-cache").textContent = cacheTotal ? `${hitRate}% cache hit (${hits}/${cacheTotal})` : "No AI calls";

  // Overview charts & tables
  const matGwp = {};
  (summary.portions || []).forEach((p) => {
    matGwp[p.resolved_material] = (matGwp[p.resolved_material] || 0) + Number(p.gwp_kgco2e || 0);
  });
  const matRows = Object.entries(matGwp)
    .map(([mat, val]) => ({ mat, val, share: (val / (totalGwp || 1)) * 100 }))
    .sort((a, b) => b.val - a.val);

  renderChart("material", "chart-material", matRows.slice(0, 8).map((r) => r.mat), matRows.slice(0, 8).map((r) => r.val), "#059669", true);
  document.getElementById("table-material").innerHTML = buildTable(
    ["Material", "GWP (kgCO2e)", "Share (%)"],
    matRows.map((r) => [r.mat, r.val.toFixed(2), `${r.share.toFixed(1)}%`])
  );

  const tierRows = Object.entries(summary.tier_gwp || {})
    .map(([k, v]) => ({
      label: TIER_LABELS[Number(k)] || `Tier ${k}`,
      val: Number(v || 0),
      count: summary.tier_counts?.[k] || 0,
    }))
    .filter((r) => r.count > 0 || r.val > 0);

  renderChart("tier", "chart-tier", tierRows.map((r) => r.label), tierRows.map((r) => r.val), "#0EA5E9", false);
  document.getElementById("table-tier").innerHTML = buildTable(
    ["Tier", "Portions", "GWP (kgCO2e)"],
    tierRows.map((r) => [r.label, r.count, r.val.toFixed(2)])
  );

  // Filters for Element & Portion Table
  populateSelect("res-mat-filter", "All materials", [...new Set((summary.portions || []).map((p) => p.resolved_material))].sort());
  populateSelect("res-cls-filter", "All IFC classes", [...new Set((summary.portions || []).map((p) => p.ifc_class))].sort());
  populateSelect("res-tier-filter", "All tiers", [...new Set((summary.portions || []).filter((p) => p.assigned_factor).map((p) => String(p.assigned_factor.tier)))].sort());

  renderPortionsTable();

  document.getElementById("export-json-btn").href = `/api/workspaces/${state.workspaceId}/export/json`;
  document.getElementById("export-csv-btn").href = `/api/workspaces/${state.workspaceId}/export/csv`;

  const steps = summary.intake_steps || [];
  document.getElementById("diagnostics-body").innerHTML = `
    <h3 class="card-subtitle-title">IFC Intake Steps</h3>
    ${buildTable(["Step", "Status", "Detail"], steps.map((s) => [s.step || "", s.status || "", s.detail || ""]))}
  `;
}

function renderPortionsTable() {
  const summary = state.workspace?.summary;
  if (!summary) return;
  const q = document.getElementById("res-search").value.trim().toLowerCase();
  const mat = document.getElementById("res-mat-filter").value;
  const cls = document.getElementById("res-cls-filter").value;
  const tier = document.getElementById("res-tier-filter").value;

  const filtered = (summary.portions || []).filter((p) => {
    const tStr = p.assigned_factor ? String(p.assigned_factor.tier) : "";
    if (mat !== "All" && p.resolved_material !== mat) return false;
    if (cls !== "All" && p.ifc_class !== cls) return false;
    if (tier !== "All" && tStr !== tier) return false;
    if (q && !`${p.name || ""} ${p.global_id} ${p.resolved_material} ${p.ifc_class} ${p.container || ""}`.toLowerCase().includes(q)) return false;
    return true;
  });

  renderPagination("res-portions-pagination", filtered, "resPortions", "portions", (slice) => {
    document.getElementById("table-portions").innerHTML = buildTable(
      ["Element", "IFC Class", "Container", "Material", "Quantity", "Factor", "Tier", "GWP (kgCO2e)"],
      slice.map((p) => [
        p.name || p.global_id,
        p.ifc_class,
        p.container || "—",
        p.resolved_material,
        p.quantity_display,
        p.assigned_factor ? `${p.assigned_factor.value} / ${p.assigned_factor.unit}` : "Unresolved",
        p.assigned_factor ? `Tier ${p.assigned_factor.tier}` : "—",
        p.gwp_kgco2e != null ? Number(p.gwp_kgco2e).toFixed(3) : "—",
      ])
    );
  });
}

function renderChart(key, canvasId, labels, values, color, horizontal) {
  if (state.charts[key]) state.charts[key].destroy();
  const ctx = document.getElementById(canvasId).getContext("2d");
  state.charts[key] = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{ data: values, backgroundColor: color, borderRadius: 6 }],
    },
    options: {
      indexAxis: horizontal ? "y" : "x",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: "#F1F5F9" } },
        y: { grid: { display: false } },
      },
    },
  });
}

/* EPD Library */
async function fetchAndRenderEpds() {
  const data = await api("/api/epds");
  state.epds = {
    corpora: data.corpora || [],
    selectedHash: data.selected_hash || "",
    records: data.records || [],
  };
  populateSelect("epd-mat-filter", "All materials", [...new Set(state.epds.records.map((r) => r.material_class))].sort());
  populateSelect("epd-country-filter", "All countries", [...new Set(state.epds.records.map((r) => r.country || "AU"))].sort());
  renderEpdTable();
  return data;
}

function syncEpdLoadingControls() {
  const st = state.epdLoadingStatus;
  const isRunning = st === "running";
  const isPaused = st === "paused";

  const startBtn = document.getElementById("refresh-epds-btn");
  const cardPauseBtn = document.getElementById("epd-card-pause-btn");
  const cardResumeBtn = document.getElementById("epd-card-resume-btn");
  const cardStopBtn = document.getElementById("epd-card-stop-btn");
  const dot = document.getElementById("epd-live-dot");
  const kicker = document.getElementById("epd-live-kicker");
  const fill = document.getElementById("epd-loading-fill");

  if (startBtn) {
    startBtn.disabled = isRunning;
    const icon = startBtn.querySelector(".material-symbols-rounded");
    const txt = startBtn.querySelector("span:last-child");
    if (isPaused) {
      if (icon) icon.textContent = "play_arrow";
      if (txt) txt.textContent = "Resume EPD load";
    } else if (isRunning) {
      if (icon) icon.textContent = "hourglass_top";
      if (txt) txt.textContent = "Loading...";
    } else {
      if (icon) icon.textContent = "play_arrow";
      if (txt) txt.textContent = "Start EPD load";
    }
  }

  if (cardPauseBtn) cardPauseBtn.classList.toggle("hidden", !isRunning);
  if (cardResumeBtn) cardResumeBtn.classList.toggle("hidden", !isPaused);
  if (cardStopBtn) cardStopBtn.disabled = !(isRunning || isPaused);
  if (dot) dot.classList.toggle("paused", isPaused);
  if (fill) fill.classList.toggle("paused", isPaused);
  if (kicker) {
    kicker.classList.toggle("paused", isPaused);
    kicker.textContent = isPaused ? "EPD loading paused" : "Loading live EPD sources";
  }
}

function setEpdLoading(active, message = "Connecting to live EPD sources...") {
  const card = document.getElementById("epd-loading-card");
  const text = document.getElementById("epd-loading-text");
  const fill = document.getElementById("epd-loading-fill");
  const pct = document.getElementById("epd-loading-pct");

  if (active) {
    card.classList.remove("hidden");
    text.textContent = message;
    if (!state.epdLoadingPoll) {
      fill.style.width = "5%";
      pct.textContent = "5%";
    }
    syncEpdLoadingControls();

    if (state.epdLoadingPoll) window.clearInterval(state.epdLoadingPoll);
    state.epdLoadingPoll = window.setInterval(async () => {
      try {
        const status = await api("/api/epds/loading");
        state.epdLoadingStatus = status.status || "idle";
        const progress = Math.max(5, Math.min(100, Number(status.pct) || 0));
        fill.style.width = `${progress}%`;
        pct.textContent = `${progress}%`;
        const countNote = status.count ? ` (${status.count} saved)` : "";
        if (status.text) text.textContent = `${status.text}${countNote}`;
        syncEpdLoadingControls();

        if (status.status === "completed") {
          setEpdLoading(false, "Live EPD loading complete");
          await fetchAndRenderEpds();
          toast(`Loaded ${status.count || state.epds.records.length} EPD records`, "success");
        } else if (status.status === "stopped") {
          window.clearInterval(state.epdLoadingPoll);
          state.epdLoadingPoll = null;
          state.epdLoadingStatus = "stopped";
          syncEpdLoadingControls();
          text.textContent = `Live EPD loading stopped${countNote}`;
          await fetchAndRenderEpds();
          toast("Live EPD loading stopped", "info");
        } else if (status.status === "error") {
          window.clearInterval(state.epdLoadingPoll);
          state.epdLoadingPoll = null;
          state.epdLoadingStatus = "error";
          syncEpdLoadingControls();
          text.textContent = status.text || `EPD loading failed: ${status.error || "Unknown error"}`;
          toast(status.error || "EPD loading failed", "error");
        } else if (status.status === "paused") {
          text.textContent = `Live EPD loading paused${countNote}`;
        }
      } catch (err) {
        text.textContent = `Unable to read EPD loading status: ${err.message}`;
      }
    }, 1000);
  } else {
    if (state.epdLoadingPoll) {
      window.clearInterval(state.epdLoadingPoll);
      state.epdLoadingPoll = null;
    }
    state.epdLoadingStatus = "idle";
    fill.style.width = "100%";
    pct.textContent = "100%";
    text.textContent = message;
    syncEpdLoadingControls();
    window.setTimeout(() => card.classList.add("hidden"), 1000);
  }
}

async function startOrResumeEpdLoading() {
  if (state.epdLoadingStatus === "paused") {
    try {
      await api("/api/epds/refresh/resume", { method: "POST" });
      state.epdLoadingStatus = "running";
      syncEpdLoadingControls();
      toast("EPD loading resumed", "success");
      if (!state.epdLoadingPoll) setEpdLoading(true, "Resuming live EPD loading...");
    } catch (err) {
      toast(err.message, "error");
    }
    return;
  }
  try {
    state.epdLoadingStatus = "running";
    setEpdLoading(true, "Connecting to live EPD sources...");
    toast("Starting live EPD loading...", "info");
    await api("/api/epds/refresh/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ workspace_id: state.workspaceId }),
    });
  } catch (err) {
    if (String(err.message).toLowerCase().includes("already running")) {
      state.epdLoadingStatus = "running";
      setEpdLoading(true, "Live EPD loading already running...");
      toast("Live EPD loading is already running", "info");
    } else {
      setEpdLoading(false, `EPD loading failed: ${err.message}`);
      document.getElementById("epd-loading-card").classList.remove("hidden");
      toast(err.message, "error");
    }
  }
}

async function syncEpdStatusNow() {
  try {
    const status = await api("/api/epds/loading");
    state.epdLoadingStatus = status.status || "idle";
    syncEpdLoadingControls();
  } catch {
    // ignore transient poll error
  }
}

async function pauseEpdLoading() {
  try {
    await api("/api/epds/refresh/pause", { method: "POST" });
    state.epdLoadingStatus = "paused";
    syncEpdLoadingControls();
    toast("EPD loading paused", "info");
  } catch (err) {
    toast(err.message, "error");
    await syncEpdStatusNow();
  }
}

async function stopEpdLoading() {
  try {
    await api("/api/epds/refresh/stop", { method: "POST" });
    state.epdLoadingStatus = "stopped";
    syncEpdLoadingControls();
    toast("Stopping EPD loading...", "info");
  } catch (err) {
    toast(err.message, "error");
    await syncEpdStatusNow();
  }
}

async function loadEpds() {
  try {
    await fetchAndRenderEpds();
    const loading = await api("/api/epds/loading");
    state.epdLoadingStatus = loading.status || "idle";
    syncEpdLoadingControls();
    if (loading.status === "running" || loading.status === "paused") {
      setEpdLoading(true, loading.text || "Live EPD loading in progress...");
    }
  } catch (err) {
    const loadingText = document.getElementById("epd-loading-text");
    loadingText.textContent = `EPD loading failed: ${err.message}`;
    document.getElementById("epd-loading-card").classList.remove("hidden");
    toast(err.message, "error");
  }
}

function renderEpdTable() {
  const records = state.epds.records || [];
  const q = document.getElementById("epd-search").value.trim().toLowerCase();
  const mat = document.getElementById("epd-mat-filter").value;
  const country = document.getElementById("epd-country-filter").value;

  const filtered = records.filter((r) => {
    if (mat !== "All" && r.material_class !== mat) return false;
    if (country !== "All" && (r.country || "AU") !== country) return false;
    if (q && !`${r.epd_id} ${r.name} ${r.material_class} ${r.source || ""}`.toLowerCase().includes(q)) return false;
    return true;
  });

  document.getElementById("epd-kpi-total").textContent = records.length;
  document.getElementById("epd-kpi-shown").textContent = filtered.length;
  document.getElementById("epd-kpi-mats").textContent = new Set(records.map((r) => r.material_class)).size;
  document.getElementById("epd-kpi-countries").textContent = new Set(records.map((r) => r.country || "AU")).size;

  renderPagination("epd-pagination", filtered, "epdLibrary", "EPDs", (slice) => {
    const tableEl = document.getElementById("table-epds");
    if (!slice.length) {
      tableEl.innerHTML = `<div style="padding:18px;color:#64748B;font-size:13px;">No matching records.</div>`;
      return;
    }
    tableEl.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>EPD ID</th><th>Product</th><th>Material</th><th>Type</th><th>Unit</th><th>GWP (A1-A3)</th><th>Country</th><th>Source</th><th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${slice.map((r) => `
            <tr>
              <td>${esc(r.epd_id)}</td>
              <td>${esc(r.name)}</td>
              <td>${esc(r.material_class)}</td>
              <td>${esc((r.tier_type || "").replace(/_/g, " "))}</td>
              <td>${esc(r.declared_unit)}</td>
              <td>${Number(r.gwp_total).toFixed(3)}</td>
              <td>${esc(r.country || "AU")}</td>
              <td>${esc(r.source || "")}</td>
              <td>
                <div class="table-actions">
                  <button type="button" class="btn-secondary btn-icon epd-edit-btn" data-epd-id="${esc(r.epd_id)}" title="Edit EPD">
                    <span class="material-symbols-rounded" style="font-size:15px;">edit</span>
                    <span>Edit</span>
                  </button>
                  <button type="button" class="btn-danger-outline btn-icon epd-delete-btn" data-epd-id="${esc(r.epd_id)}" title="Delete EPD">
                    <span class="material-symbols-rounded" style="font-size:15px;">delete</span>
                  </button>
                </div>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
  });
}

function openEpdModal(mode, record = null) {
  state.epdModalMode = mode;
  state.epdEditingId = mode === "edit" && record ? record.epd_id : null;
  document.getElementById("epd-modal-title").textContent = mode === "edit" ? `Edit EPD · ${record.epd_id}` : "Add EPD record";
  document.getElementById("epd-modal-submit").textContent = mode === "edit" ? "Update EPD" : "Add EPD";
  const errEl = document.getElementById("epd-form-error");
  errEl.classList.add("hidden");
  errEl.textContent = "";

  const idInput = document.getElementById("epd-f-id");
  idInput.value = record?.epd_id || "";
  idInput.disabled = mode === "edit";
  document.getElementById("epd-f-material").value = record?.material_class || "";
  document.getElementById("epd-f-name").value = record?.name || "";
  document.getElementById("epd-f-tier").value = record?.tier_type || "product_specific";
  document.getElementById("epd-f-pcr").value = record?.pcr || "EN 15804+A2";
  document.getElementById("epd-f-unit").value = record?.declared_unit || "m3";
  document.getElementById("epd-f-gwp").value = record?.gwp_total ?? "";
  document.getElementById("epd-f-modules").value = Array.isArray(record?.modules) ? record.modules.join(", ") : "A1-A3";
  document.getElementById("epd-f-valid").value = record?.valid_until || new Date(Date.now() + 365 * 86400000 * 5).toISOString().slice(0, 10);
  document.getElementById("epd-f-country").value = record?.country || "AU";
  document.getElementById("epd-f-source").value = record?.source || "Manual EPD Entry";
  document.getElementById("epd-f-density").value = record?.density_kg_m3 ?? "";
  document.getElementById("epd-f-thickness").value = record?.thickness_m ?? "";
  document.getElementById("epd-f-fossil").value = record?.gwp_fossil ?? "";
  document.getElementById("epd-f-biogenic").value = record?.gwp_biogenic ?? "";
  document.getElementById("epd-f-luluc").value = record?.gwp_luluc ?? "";

  openModal("epd-modal");
}

function parseOptionalFloat(id) {
  const raw = document.getElementById(id).value.trim();
  if (raw === "") return null;
  const num = Number(raw);
  return Number.isFinite(num) ? num : null;
}

async function submitEpdForm(e) {
  e.preventDefault();
  const errEl = document.getElementById("epd-form-error");
  errEl.classList.add("hidden");

  const modules = document.getElementById("epd-f-modules").value
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  if (!modules.length) {
    errEl.textContent = "Provide at least one module (e.g. A1-A3).";
    errEl.classList.remove("hidden");
    return;
  }

  const payload = {
    epd_id: document.getElementById("epd-f-id").value.trim(),
    material_class: document.getElementById("epd-f-material").value.trim(),
    name: document.getElementById("epd-f-name").value.trim(),
    tier_type: document.getElementById("epd-f-tier").value,
    pcr: document.getElementById("epd-f-pcr").value.trim(),
    declared_unit: document.getElementById("epd-f-unit").value,
    gwp_total: Number(document.getElementById("epd-f-gwp").value),
    modules,
    valid_until: document.getElementById("epd-f-valid").value,
    country: document.getElementById("epd-f-country").value.trim() || "AU",
    source: document.getElementById("epd-f-source").value.trim() || "Manual EPD Entry",
    density_kg_m3: parseOptionalFloat("epd-f-density"),
    thickness_m: parseOptionalFloat("epd-f-thickness"),
    gwp_fossil: parseOptionalFloat("epd-f-fossil"),
    gwp_biogenic: parseOptionalFloat("epd-f-biogenic"),
    gwp_luluc: parseOptionalFloat("epd-f-luluc"),
  };
  if (state.epds.selectedHash) payload.corpus_hash = state.epds.selectedHash;

  try {
    if (state.epdModalMode === "edit" && state.epdEditingId) {
      await api(`/api/epds/${encodeURIComponent(state.epdEditingId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      toast(`Updated EPD "${state.epdEditingId}"`, "success");
    } else {
      await api("/api/epds", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      toast(`Added EPD "${payload.epd_id}"`, "success");
    }
    closeModal("epd-modal");
    await fetchAndRenderEpds();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  }
}

function requestDeleteEpd(epdId) {
  showConfirmModal({
    title: "Delete EPD record",
    message: `Are you sure you want to delete EPD "${epdId}" from the library?`,
    confirmText: "Delete EPD",
    onConfirm: async () => {
      try {
        const qs = state.epds.selectedHash ? `?corpus_hash=${encodeURIComponent(state.epds.selectedHash)}` : "";
        await api(`/api/epds/${encodeURIComponent(epdId)}${qs}`, { method: "DELETE" });
        closeModal("confirm-modal");
        await fetchAndRenderEpds();
        toast(`Deleted EPD "${epdId}"`, "success");
      } catch (err) {
        closeModal("confirm-modal");
        toast(err.message, "error");
      }
    },
  });
}

/* Execution History */
async function loadRuns() {
  if (!state.workspaceId) return;
  try {
    const data = await api(`/api/workspaces/${state.workspaceId}/runs`);
    state.runs = data.runs || [];
    const emptyEl = document.getElementById("history-empty");
    const contentEl = document.getElementById("history-content");

    if (state.runs.length === 0) {
      contentEl.classList.add("hidden");
      renderEmptyCard("history-empty", "history", "No execution runs yet", "Run an assessment to inspect IFC import, EPD loading, AI agent, review, and calculation stages.");
      return;
    }

    emptyEl.classList.add("hidden");
    contentEl.classList.remove("hidden");

    const sel = document.getElementById("history-run-select");
    sel.innerHTML = state.runs
      .map((r) => `<option value="${esc(r.run_id)}">${esc(r.started_at)} · ${esc(r.status)}</option>`)
      .join("");
    await loadRunDetail(sel.value);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function loadRunDetail(runId) {
  if (!runId || !state.workspaceId) return;
  const run = await api(`/api/workspaces/${state.workspaceId}/runs/${runId}`);
  state.selectedRun = run;

  document.getElementById("hist-kpi-status").textContent = (run.status || "").replace(/_/g, " ");
  document.getElementById("hist-kpi-events").textContent = (run.events || []).length;
  const s = run.summary;
  document.getElementById("hist-kpi-tokens").textContent = s ? `${s.total_tokens_in.toLocaleString()} / ${s.total_tokens_out.toLocaleString()}` : "—";
  document.getElementById("hist-kpi-cost").textContent = s ? `$${Number(s.total_cost_usd || 0).toFixed(4)}` : "—";

  renderPagination("hist-timeline-pagination", run.events || [], "histTimeline", "events", (slice) => {
    document.getElementById("hist-timeline-list").innerHTML = slice.map(renderEventCard).join("");
  });

  const decisions = s?.audit_records || [];
  renderPagination("hist-decisions-pagination", decisions, "histDecisions", "decisions", (slice, startIdx) => {
    document.getElementById("hist-decisions-list").innerHTML = slice.length
      ? slice
          .map(
            (r, i) => `
          <details class="card" style="padding:12px 16px;">
            <summary style="cursor:pointer;font-weight:600;font-size:13.5px;">${startIdx + i + 1}. ${esc(String(r.agent).toUpperCase())} | ${esc(r.model_id)} | ${esc(r.global_id)}#${r.portion_index} ${r.cache_hit ? "· cached" : ""}</summary>
            <pre style="margin:10px 0 0 0;font-size:12px;background:#F8FAFC;padding:10px;border-radius:8px;overflow-x:auto;">${esc(JSON.stringify(r.decision, null, 2))}</pre>
          </details>
        `
          )
          .join("")
      : `<div class="card-note">No agent or rule audit records saved for this pass.</div>`;
  });
}

/* Helpers */
function populateSelect(id, allLabel, options) {
  const el = document.getElementById(id);
  const current = el.value;
  el.innerHTML = `<option value="All">${esc(allLabel)}</option>` + options.map((o) => `<option value="${esc(o)}">${esc(o)}</option>`).join("");
  if (options.includes(current)) el.value = current;
}

function buildTable(headers, rows) {
  if (!rows.length) return `<div style="padding:18px;color:#64748B;font-size:13px;">No matching records.</div>`;
  return `
    <table class="data-table">
      <thead><tr>${headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody>
    </table>
  `;
}

/* Event Bindings */
document.addEventListener("DOMContentLoaded", () => {
  const sidebar = document.getElementById("sidebar");
  const openBtn = document.getElementById("sidebar-open-btn");
  const backdrop = document.getElementById("sidebar-backdrop");
  const isMobile = () => window.innerWidth <= 960;

  function closeMobileDrawer() {
    sidebar.classList.remove("mobile-open");
    backdrop.classList.add("hidden");
  }

  document.getElementById("mobile-menu-btn").addEventListener("click", () => {
    sidebar.classList.add("mobile-open");
    backdrop.classList.remove("hidden");
  });
  backdrop.addEventListener("click", closeMobileDrawer);

  document.getElementById("sidebar-close-btn").addEventListener("click", () => {
    if (isMobile()) {
      closeMobileDrawer();
    } else {
      sidebar.classList.add("collapsed");
      openBtn.classList.remove("hidden");
    }
  });
  openBtn.addEventListener("click", () => {
    sidebar.classList.remove("collapsed");
    openBtn.classList.add("hidden");
  });

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchPage(btn.dataset.page);
      if (isMobile()) closeMobileDrawer();
    });
  });

  document.querySelectorAll(".tabs-bar").forEach((bar) => {
    bar.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        bar.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const parent = bar.parentElement;
        parent.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
        document.getElementById(btn.dataset.tab).classList.add("active");
      });
    });
  });

  document.getElementById("new-workspace-btn").addEventListener("click", createWorkspace);
  document.getElementById("rename-workspace-btn").addEventListener("click", openRenameWorkspaceModal);
  document.getElementById("delete-workspace-btn").addEventListener("click", requestDeleteWorkspace);
  document.getElementById("ws-rename-form").addEventListener("submit", submitRenameWorkspace);

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });
  document.getElementById("confirm-modal-submit").addEventListener("click", () => {
    if (typeof state.confirmCallback === "function") {
      const fn = state.confirmCallback;
      state.confirmCallback = null;
      fn();
    }
  });

  const wsDropdown = document.getElementById("ws-dropdown");
  const wsMenu = document.getElementById("ws-dropdown-menu");
  document.getElementById("ws-dropdown-trigger").addEventListener("click", (e) => {
    e.stopPropagation();
    const isOpen = !wsMenu.classList.contains("hidden");
    wsMenu.classList.toggle("hidden", isOpen);
    wsDropdown.classList.toggle("open", !isOpen);
  });
  document.addEventListener("click", (e) => {
    if (!wsDropdown.contains(e.target)) {
      wsMenu.classList.add("hidden");
      wsDropdown.classList.remove("open");
    }
  });

  const fileInput = document.getElementById("ifc-file-input");
  const dropzone = document.getElementById("ifc-dropzone");
  document.getElementById("ifc-browse-btn").addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => {
    if (e.target.files[0]) uploadIfcFile(e.target.files[0]);
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files[0]) uploadIfcFile(e.dataTransfer.files[0]);
  });

  document.getElementById("start-assessment-btn").addEventListener("click", startAssessment);
  document.getElementById("pause-assessment-btn").addEventListener("click", pauseAssessment);
  document.getElementById("stop-assessment-btn").addEventListener("click", stopAssessment);
  document.getElementById("live-pause-btn").addEventListener("click", pauseAssessment);
  document.getElementById("live-resume-btn").addEventListener("click", resumeAssessment);
  document.getElementById("live-stop-btn").addEventListener("click", stopAssessment);

  document.getElementById("review-unsaved-first-btn").addEventListener("click", () => {
    state.reviewFilterUnsavedFirst = !state.reviewFilterUnsavedFirst;
    state.pagination.revMat.page = 1;
    state.pagination.revOther.page = 1;
    renderReviewView();
  });
  document.getElementById("review-unsaved-only-btn").addEventListener("click", () => {
    state.reviewFilterUnsavedOnly = !state.reviewFilterUnsavedOnly;
    state.pagination.revMat.page = 1;
    state.pagination.revOther.page = 1;
    renderReviewView();
  });
  document.getElementById("rerun-from-review-btn").addEventListener("click", () => {
    switchPage("assessment");
    startAssessment();
  });

  ["res-search", "res-mat-filter", "res-cls-filter", "res-tier-filter"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => {
      state.pagination.resPortions.page = 1;
      renderPortionsTable();
    });
  });

  ["epd-search", "epd-mat-filter", "epd-country-filter"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => {
      state.pagination.epdLibrary.page = 1;
      renderEpdTable();
    });
  });
  document.getElementById("add-epd-btn").addEventListener("click", () => openEpdModal("create"));
  document.getElementById("epd-form").addEventListener("submit", submitEpdForm);
  document.getElementById("table-epds").addEventListener("click", (e) => {
    const editBtn = e.target.closest(".epd-edit-btn");
    if (editBtn) {
      const rec = state.epds.records.find((r) => r.epd_id === editBtn.dataset.epdId);
      if (rec) openEpdModal("edit", rec);
      return;
    }
    const delBtn = e.target.closest(".epd-delete-btn");
    if (delBtn) {
      requestDeleteEpd(delBtn.dataset.epdId);
    }
  });
  document.getElementById("refresh-epds-btn").addEventListener("click", startOrResumeEpdLoading);
  document.getElementById("epd-card-pause-btn").addEventListener("click", pauseEpdLoading);
  document.getElementById("epd-card-resume-btn").addEventListener("click", startOrResumeEpdLoading);
  document.getElementById("epd-card-stop-btn").addEventListener("click", stopEpdLoading);

  document.getElementById("history-run-select").addEventListener("change", (e) => loadRunDetail(e.target.value));

  loadWorkspaces();
});
