const state = {
  view: "overview",
  followUpFilter: "pending",
  outageSimulated: false,
  selectedLeadId: null,
  timer: null,
};

const VIEW_META = {
  overview: {
    title: "Overview",
    subtitle: "Real-time lead ingestion, deduplication, HubSpot sync & follow-up monitoring",
  },
  leads: {
    title: "Leads Directory",
    subtitle: "Search, filter, inspect duplicate merge history, and trigger CRM syncs",
  },
  sync: {
    title: "HubSpot Sync & Retry Queue",
    subtitle: "DB-backed background worker, outage simulation, exponential backoff & bidirectional webhooks",
  },
  followups: {
    title: "Follow-Up Tasks",
    subtitle: "Automated sales outreach tasks scheduled under your configured SLA policy",
  },
  reps: {
    title: "Sales Representatives",
    subtitle: "Persistent round-robin assignment pool and live workload distribution",
  },
  integrations: {
    title: "Integrations & Test Forms",
    subtitle: "Test website lead capture, Google Sheets CSV imports, and webhook payloads",
  },
  activity: {
    title: "Activity & Audit Log",
    subtitle: "Chronological event stream across ingestion, deduplication, sync, and follow-ups",
  },
};

const newLeadModal = new bootstrap.Modal(document.getElementById("newLeadModal"));
const leadDetailModal = new bootstrap.Modal(document.getElementById("leadDetailModal"));
const newRepModal = new bootstrap.Modal(document.getElementById("newRepModal"));

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function fmtRelative(iso) {
  if (!iso) return "—";
  const diffSec = Math.round((new Date(iso).getTime() - Date.now()) / 1000);
  const abs = Math.abs(diffSec);
  if (abs < 60) return diffSec >= 0 ? `in ${abs}s` : `${abs}s ago`;
  const min = Math.round(abs / 60);
  if (min < 60) return diffSec >= 0 ? `in ${min}m` : `${min}m ago`;
  const hr = Math.round(min / 60);
  return diffSec >= 0 ? `in ${hr}h` : `${hr}h ago`;
}

function showToast(message, variant = "primary") {
  const container = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = `toast align-items-center text-bg-${variant} border-0`;
  el.setAttribute("role", "alert");
  el.innerHTML = `
    <div class="d-flex">
      <div class="toast-body small">${escapeHtml(message)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div>`;
  container.appendChild(el);
  const toast = new bootstrap.Toast(el, { delay: 3800 });
  toast.show();
  el.addEventListener("hidden.bs.toast", () => el.remove());
}

async function api(url, options = {}) {
  const resp = await fetch(url, options);
  if (resp.status === 204) return null;
  let data = null;
  try {
    data = await resp.json();
  } catch {
    data = null;
  }
  if (!resp.ok) {
    const msg = data?.detail
      ? typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail)
      : `Request failed (${resp.status})`;
    throw new Error(msg);
  }
  return data;
}

function badgeForStatus(status) {
  const map = {
    new: "badge-soft-primary",
    contacted: "badge-soft-info",
    qualified: "badge-soft-warning",
    converted: "badge-soft-success",
    lost: "badge-soft-secondary",
  };
  return `<span class="badge ${map[status] || "badge-soft-secondary"} text-capitalize">${escapeHtml(status)}</span>`;
}

function badgeForSync(status) {
  const map = {
    synced: "badge-soft-success",
    succeeded: "badge-soft-success",
    pending: "badge-soft-secondary",
    processing: "badge-soft-primary",
    retrying: "badge-soft-warning",
    failed: "badge-soft-danger",
    dead_letter: "badge-soft-danger",
  };
  const label = (status || "").replace("_", " ");
  return `<span class="badge ${map[status] || "badge-soft-secondary"} text-capitalize">${escapeHtml(label)}</span>`;
}

function badgeForSource(source) {
  const labels = {
    website: ["bi-globe2", "Website"],
    google_sheets: ["bi-file-earmark-spreadsheet", "Google Sheets"],
    email: ["bi-envelope", "Email"],
    api: ["bi-braces", "REST API"],
    hubspot_webhook: ["bi-arrow-left-right", "HubSpot"],
  };
  const [icon, label] = labels[source] || ["bi-dot", source];
  return `<span class="small text-nowrap"><i class="bi ${icon} me-1 text-muted"></i>${escapeHtml(label)}</span>`;
}

function activityIcon(level) {
  const icons = {
    success: ["act-success", "bi-check-lg"],
    warning: ["act-warning", "bi-exclamation-triangle"],
    error: ["act-error", "bi-x-octagon"],
    info: ["act-info", "bi-info-lg"],
  };
  const [cls, icon] = icons[level] || icons.info;
  return `<div class="activity-icon ${cls}"><i class="bi ${icon}"></i></div>`;
}

function renderActivityList(containerId, items) {
  const el = document.getElementById(containerId);
  if (!items || !items.length) {
    el.innerHTML = `<div class="p-4 text-center text-muted small">No automation events yet.</div>`;
    return;
  }
  el.innerHTML = items
    .map(
      (a) => `
      <div class="activity-item">
        ${activityIcon(a.level)}
        <div class="flex-grow-1 min-w-0">
          <div class="small fw-medium">${escapeHtml(a.summary)}</div>
          <div class="text-muted" style="font-size: 0.74rem;">
            <span class="me-2">${escapeHtml(a.event_type)}</span>
            <span class="me-2">&middot; actor: <strong>${escapeHtml(a.actor)}</strong></span>
            <span>&middot; ${escapeHtml(fmtDate(a.created_at))} (${escapeHtml(fmtRelative(a.created_at))})</span>
          </div>
        </div>
      </div>`
    )
    .join("");
}

function renderBreakdowns(containerId, map, total, colorClass) {
  const el = document.getElementById(containerId);
  const entries = Object.entries(map || {}).sort((a, b) => b[1] - a[1]);
  if (!entries.length) {
    el.innerHTML = `<div class="text-muted small">No data yet.</div>`;
    return;
  }
  el.innerHTML = entries
    .map(([key, count]) => {
      const pct = total ? Math.round((count / total) * 100) : 0;
      const label = key.replaceAll("_", " ");
      return `
        <div class="breakdown-row">
          <div class="breakdown-meta">
            <span class="text-capitalize fw-medium">${escapeHtml(label)}</span>
            <span class="text-muted">${count} (${pct}%)</span>
          </div>
          <div class="progress" style="height: 7px;">
            <div class="progress-bar ${colorClass}" style="width: ${pct}%;"></div>
          </div>
        </div>`;
    })
    .join("");
}

function switchView(viewName) {
  state.view = viewName;
  document.querySelectorAll(".sidebar-nav .nav-link").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.classList.toggle("d-none", sec.id !== `view-${viewName}`);
  });
  const meta = VIEW_META[viewName];
  if (meta) {
    document.getElementById("pageTitle").textContent = meta.title;
    document.getElementById("pageSubtitle").textContent = meta.subtitle;
  }
  refreshCurrentView();
}

function applyOutageUi(enabled) {
  state.outageSimulated = Boolean(enabled);
  document.getElementById("outageBanner").classList.toggle("d-none", !enabled);
  document.getElementById("topbarOutageBtn").classList.toggle("d-none", !enabled);
  const btn = document.getElementById("btnToggleOutage");
  if (btn) {
    if (enabled) {
      btn.className = "btn btn-sm btn-danger";
      btn.innerHTML = `<i class="bi bi-wifi me-1"></i>Restore HubSpot CRM`;
    } else {
      btn.className = "btn btn-sm btn-outline-danger";
      btn.innerHTML = `<i class="bi bi-wifi-off me-1"></i>Simulate HubSpot Outage`;
    }
  }
}

async function loadMetrics() {
  const m = await api("/api/dashboard/metrics");
  document.getElementById("kpiTotal").textContent = m.total_leads;
  document.getElementById("kpiAssigned").textContent = m.assigned_leads;
  document.getElementById("kpiNew").textContent = m.new_leads;
  document.getElementById("kpiSynced").textContent = m.synced_leads;
  document.getElementById("kpiPendingSync").textContent = m.pending_sync_leads;
  document.getElementById("kpiFailed").textContent = m.failed_syncs;
  document.getElementById("kpiFollowups").textContent = m.pending_follow_ups;
  document.getElementById("kpiOverdue").textContent = m.overdue_follow_ups;
  document.getElementById("kpiDuplicates").textContent = m.duplicates_merged;
  document.getElementById("kpiWebhooks").textContent = m.webhook_events_processed;
  document.getElementById("roiDaily").textContent = m.estimated_hours_saved_daily;
  document.getElementById("roiMonthly").textContent = m.estimated_hours_saved_monthly;

  // Nav badges
  document.getElementById("navLeadsCount").textContent = m.total_leads;
  document.getElementById("navFollowupsCount").textContent = m.pending_follow_ups;
  const failedBadge = document.getElementById("navFailedCount");
  failedBadge.textContent = m.failed_syncs;
  failedBadge.classList.toggle("d-none", m.failed_syncs === 0);

  // Worker indicator
  const dot = document.getElementById("workerDot");
  dot.className = `status-dot ${m.worker_running ? "dot-success" : "dot-danger"}`;
  document.getElementById("workerLabel").textContent = m.worker_running ? "Worker Active" : "Worker Stopped";
  document.getElementById("crmModeBadge").textContent = m.hubspot_mode === "live" ? "Live" : "Simulator";

  applyOutageUi(m.hubspot_simulate_outage);
  renderBreakdowns("sourceBreakdown", m.by_source, m.total_leads, "bg-primary");
  renderBreakdowns("statusBreakdown", m.by_status, m.total_leads, "bg-success");
  renderActivityList("overviewActivity", m.recent_activity);
}

async function loadLeadsView() {
  const params = new URLSearchParams();
  const q = document.getElementById("leadSearch").value.trim();
  const source = document.getElementById("filterSource").value;
  const status = document.getElementById("filterStatus").value;
  const sync = document.getElementById("filterSync").value;
  const dupOnly = document.getElementById("filterDuplicates").checked;
  if (q) params.set("q", q);
  if (source) params.set("source", source);
  if (status) params.set("status", status);
  if (sync) params.set("sync_status", sync);
  if (dupOnly) params.set("duplicates_only", "true");

  const leads = await api(`/api/leads?${params.toString()}`);
  const tbody = document.getElementById("leadsTableBody");
  if (!leads.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="text-center text-muted py-4">No leads match the current filters.</td></tr>`;
    return;
  }
  tbody.innerHTML = leads
    .map(
      (l) => `
      <tr class="clickable-row" onclick="openLeadDetail(${l.id})">
        <td>
          <div class="fw-semibold">${escapeHtml(l.name)}</div>
          <div class="small text-muted">${escapeHtml(l.email)}</div>
        </td>
        <td>
          <div>${escapeHtml(l.company || "—")}</div>
          <div class="small text-muted">${escapeHtml(l.phone || "")}</div>
        </td>
        <td>${badgeForSource(l.source)}</td>
        <td>${badgeForStatus(l.status)}</td>
        <td>${l.assigned_rep_name ? escapeHtml(l.assigned_rep_name) : '<span class="text-muted">Unassigned</span>'}</td>
        <td>
          ${badgeForSync(l.sync_status)}
          ${l.hubspot_contact_id ? `<div class="text-muted" style="font-size:0.71rem;">${escapeHtml(l.hubspot_contact_id)}</div>` : ""}
        </td>
        <td>
          ${
            l.duplicate_count > 0
              ? `<span class="badge badge-soft-info">${l.duplicate_count} merged</span>`
              : `<span class="text-muted small">0</span>`
          }
        </td>
        <td class="text-end" onclick="event.stopPropagation()">
          <button class="btn btn-sm btn-outline-secondary py-0 px-2" onclick="openLeadDetail(${l.id})" title="Inspect lead">
            <i class="bi bi-eye"></i>
          </button>
        </td>
      </tr>`
    )
    .join("");
}

async function loadSyncView() {
  const filter = document.getElementById("syncJobFilter").value;
  const [jobs, hs, webhooks] = await Promise.all([
    api(`/api/sync/jobs${filter ? `?status=${filter}` : ""}`),
    api("/api/sync/hubspot-contacts"),
    api("/api/webhooks/events"),
  ]);

  const jBody = document.getElementById("syncJobsTableBody");
  if (!jobs.length) {
    jBody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">No sync jobs found.</td></tr>`;
  } else {
    jBody.innerHTML = jobs
      .map(
        (j) => `
        <tr>
          <td class="text-muted small">#${j.id}</td>
          <td>
            <div class="fw-medium">${escapeHtml(j.lead_name || `Lead #${j.lead_id}`)}</div>
            <div class="small text-muted">${escapeHtml(j.lead_email || "")}</div>
          </td>
          <td>${badgeForSync(j.status)}</td>
          <td class="small">${j.attempts} / ${j.max_attempts}</td>
          <td class="small text-muted">${j.status === "succeeded" ? "—" : escapeHtml(fmtRelative(j.next_retry_at))}</td>
          <td class="small" style="max-width: 300px;">
            ${
              j.last_error
                ? `<span class="text-danger">${escapeHtml(j.last_error)}</span>`
                : `<span class="text-success">${escapeHtml(j.result_summary || "Queued")}</span>`
            }
          </td>
          <td class="text-end">
            ${
              j.status !== "succeeded"
                ? `<button class="btn btn-sm btn-outline-primary py-0 px-2" onclick="retryJob(${j.id})">Retry</button>`
                : `<span class="text-muted small"><i class="bi bi-check-all text-success"></i></span>`
            }
          </td>
        </tr>`
      )
      .join("");
  }

  document.getElementById("hsStoreMode").textContent = hs.mode === "live" ? "Live API" : "Simulator";
  document.getElementById("hsContactsCount").textContent = `${hs.contacts.length} records`;
  const hBody = document.getElementById("hsContactsTableBody");
  if (!hs.contacts.length) {
    hBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">${escapeHtml(hs.note || "No contacts synced yet.")}</td></tr>`;
  } else {
    hBody.innerHTML = hs.contacts
      .map(
        (c) => `
        <tr>
          <td><code class="small">${escapeHtml(c.hubspot_id)}</code></td>
          <td>
            <div class="fw-medium small">${escapeHtml(`${c.firstname || ""} ${c.lastname || ""}`.trim() || "—")}</div>
            <div class="text-muted" style="font-size:0.72rem;">${escapeHtml(c.email)}</div>
          </td>
          <td class="small">${escapeHtml(c.phone || "—")}</td>
          <td class="small">${escapeHtml(c.company || "—")}</td>
          <td><span class="badge ${c.last_modified_by === "hubspot_ui" ? "badge-soft-warning" : "badge-soft-secondary"}">${escapeHtml(c.last_modified_by)}</span></td>
        </tr>`
      )
      .join("");
  }

  const wBody = document.getElementById("webhookEventsTableBody");
  if (!webhooks.length) {
    wBody.innerHTML = `<tr><td colspan="3" class="text-center text-muted py-3">No inbound webhooks yet. Open a Lead to simulate a HubSpot update!</td></tr>`;
  } else {
    wBody.innerHTML = webhooks
      .map((w) => {
        const cls =
          w.status === "processed"
            ? "badge-soft-success"
            : w.status.includes("ignored")
            ? "badge-soft-info"
            : "badge-soft-warning";
        return `
          <tr>
            <td><code style="font-size:0.71rem;">${escapeHtml(w.event_id)}</code></td>
            <td><span class="badge ${cls}">${escapeHtml(w.status)}</span></td>
            <td class="small text-muted">${escapeHtml(w.details || "")}</td>
          </tr>`;
      })
      .join("");
  }
}

async function loadFollowUpsView() {
  const params = new URLSearchParams();
  if (state.followUpFilter === "overdue") {
    params.set("status", "pending");
    params.set("overdue_only", "true");
  } else if (state.followUpFilter) {
    params.set("status", state.followUpFilter);
  }
  const tasks = await api(`/api/followups?${params.toString()}`);
  const tbody = document.getElementById("followupsTableBody");
  if (!tasks.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">No follow-up tasks in this view.</td></tr>`;
    return;
  }
  tbody.innerHTML = tasks
    .map((t) => {
      const pCls = t.priority === "high" ? "badge-soft-danger" : "badge-soft-warning";
      return `
        <tr>
          <td>
            <div class="fw-medium">${escapeHtml(t.title)}</div>
            <div class="small text-muted">${escapeHtml(t.description || "")}</div>
          </td>
          <td>
            <div class="small fw-medium">${escapeHtml(t.lead_name || "—")}</div>
            <div class="text-muted" style="font-size:0.73rem;">${escapeHtml(t.lead_company || "")}</div>
          </td>
          <td class="small">${escapeHtml(t.assigned_rep_name || "Unassigned")}</td>
          <td><span class="badge ${pCls} text-capitalize">${escapeHtml(t.priority)}</span></td>
          <td class="small">
            <div class="${t.is_overdue ? "text-danger fw-semibold" : ""}">${escapeHtml(fmtDate(t.due_at))}</div>
            <div class="text-muted" style="font-size:0.72rem;">${t.status === "pending" ? escapeHtml(fmtRelative(t.due_at)) : ""}</div>
          </td>
          <td>
            ${
              t.is_overdue
                ? `<span class="badge badge-soft-danger">Overdue</span>`
                : `<span class="badge ${t.status === "completed" ? "badge-soft-success" : "badge-soft-primary"} text-capitalize">${escapeHtml(t.status)}</span>`
            }
          </td>
          <td class="text-end">
            ${
              t.status === "pending"
                ? `<button class="btn btn-sm btn-outline-success py-0 px-2" onclick="completeFollowUp(${t.id})"><i class="bi bi-check2 me-1"></i>Done</button>`
                : `<span class="small text-muted">${escapeHtml(fmtDate(t.completed_at))}</span>`
            }
          </td>
        </tr>`;
    })
    .join("");
}

async function loadRepsView() {
  const reps = await api("/api/reps");
  const grid = document.getElementById("repsGrid");
  if (!reps.length) {
    grid.innerHTML = `<div class="col-12 text-center text-muted py-4">No sales reps configured yet.</div>`;
    return;
  }
  grid.innerHTML = reps
    .map((r) => {
      const initials = r.name
        .split(" ")
        .map((p) => p[0])
        .slice(0, 2)
        .join("")
        .toUpperCase();
      return `
        <div class="col-md-6 col-xl-4">
          <div class="rep-card ${r.is_next_in_rotation ? "is-next" : ""}">
            <div class="d-flex justify-content-between align-items-start mb-3">
              <div class="d-flex align-items-center gap-2">
                <div class="rep-avatar">${escapeHtml(initials)}</div>
                <div>
                  <div class="fw-semibold">${escapeHtml(r.name)}</div>
                  <div class="small text-muted">${escapeHtml(r.role)}</div>
                </div>
              </div>
              ${r.is_next_in_rotation ? `<span class="badge bg-primary">NEXT</span>` : ""}
            </div>
            <div class="small text-muted mb-3"><i class="bi bi-envelope me-1"></i>${escapeHtml(r.email)}</div>
            <div class="row g-2 text-center mb-3">
              <div class="col-6">
                <div class="p-2 rounded bg-light">
                  <div class="fw-bold fs-5">${r.assigned_lead_count}</div>
                  <div class="text-muted" style="font-size:0.72rem;">Assigned Leads</div>
                </div>
              </div>
              <div class="col-6">
                <div class="p-2 rounded bg-light">
                  <div class="fw-bold fs-5">${r.pending_followup_count}</div>
                  <div class="text-muted" style="font-size:0.72rem;">Open Follow-Ups</div>
                </div>
              </div>
            </div>
            <div class="d-flex justify-content-between align-items-center pt-2 border-top">
              <span class="small ${r.is_active ? "text-success fw-medium" : "text-muted"}">
                ${r.is_active ? "Active in rotation" : "Paused"}
              </span>
              <div class="form-check form-switch mb-0">
                <input class="form-check-input" type="checkbox" ${r.is_active ? "checked" : ""}
                  onchange="toggleRepActive(${r.id}, this.checked)" />
              </div>
            </div>
          </div>
        </div>`;
    })
    .join("");
}

async function loadActivityView() {
  const level = document.getElementById("activityLevelFilter").value;
  const items = await api(`/api/dashboard/activity${level ? `?level=${level}` : ""}`);
  renderActivityList("fullActivityList", items);
}

async function refreshCurrentView() {
  try {
    await loadMetrics();
    if (state.view === "leads") await loadLeadsView();
    else if (state.view === "sync") await loadSyncView();
    else if (state.view === "followups") await loadFollowUpsView();
    else if (state.view === "reps") await loadRepsView();
    else if (state.view === "activity") await loadActivityView();
  } catch (err) {
    console.error(err);
  }
}

// Actions
function openNewLeadModal() {
  document.getElementById("newLeadForm").reset();
  newLeadModal.show();
}

function openNewRepModal() {
  document.getElementById("newRepForm").reset();
  newRepModal.show();
}

async function openLeadDetail(leadId) {
  state.selectedLeadId = leadId;
  try {
    const l = await api(`/api/leads/${leadId}`);
    document.getElementById("detailLeadName").textContent = l.name;
    document.getElementById("detailLeadMeta").innerHTML =
      `${escapeHtml(l.email)} &middot; HubSpot ID: <code>${escapeHtml(l.hubspot_contact_id || "pending")}</code> &middot; Last origin: <strong>${escapeHtml(l.last_modified_origin)}</strong>`;

    const inquiriesHtml = l.inquiries.length
      ? l.inquiries
          .map(
            (i) => `
            <div class="border rounded p-2 mb-2 small ${i.was_duplicate ? "bg-warning-subtle border-warning-subtle" : "bg-light"}">
              <div class="d-flex justify-content-between">
                <span><strong>${escapeHtml(i.source)}</strong> ${i.was_duplicate ? `<span class="badge bg-warning text-dark ms-1">Duplicate merged (${escapeHtml(i.matched_by)})</span>` : `<span class="badge bg-success ms-1">Initial</span>`}</span>
                <span class="text-muted">${escapeHtml(fmtDate(i.created_at))}</span>
              </div>
              <div class="text-muted mt-1">${escapeHtml(i.merge_notes || "")}</div>
            </div>`
          )
          .join("")
      : `<div class="text-muted small">No inquiries logged.</div>`;

    document.getElementById("leadDetailBody").innerHTML = `
      <div class="row g-3 mb-3">
        <div class="col-md-6">
          <div class="p-3 rounded border bg-light h-100">
            <div class="small fw-semibold text-uppercase text-muted mb-2">Contact Profile</div>
            <div class="small mb-1"><strong>Company:</strong> ${escapeHtml(l.company || "—")}</div>
            <div class="small mb-1"><strong>Title:</strong> ${escapeHtml(l.job_title || "—")}</div>
            <div class="small mb-1"><strong>Phone:</strong> ${escapeHtml(l.phone || "—")}</div>
            <div class="small mb-1"><strong>Status:</strong> ${badgeForStatus(l.status)}</div>
            <div class="small mb-1"><strong>Assigned Rep:</strong> ${escapeHtml(l.assigned_rep_name || "Unassigned")}</div>
            <div class="small"><strong>Sync Status:</strong> ${badgeForSync(l.sync_status)}</div>
            ${l.message ? `<div class="small mt-2 pt-2 border-top text-muted">${escapeHtml(l.message)}</div>` : ""}
          </div>
        </div>
        <div class="col-md-6">
          <div class="p-3 rounded border h-100">
            <div class="small fw-semibold text-uppercase text-muted mb-2">
              <i class="bi bi-arrow-left-right me-1 text-primary"></i>Simulate Inbound HubSpot Update
            </div>
            <p class="text-muted" style="font-size:0.75rem;">Test bidirectional sync: pretend a sales rep updated this contact directly in HubSpot CRM.</p>
            <div class="mb-2">
              <label class="form-label small mb-1">New Phone in HubSpot</label>
              <input type="text" class="form-control form-control-sm" id="simHsPhone" value="${escapeHtml(l.phone || "+91-9999888877")}" />
            </div>
            <div class="mb-2">
              <label class="form-label small mb-1">New Status in HubSpot</label>
              <select class="form-select form-select-sm" id="simHsStatus">
                <option value="new" ${l.status === "new" ? "selected" : ""}>new</option>
                <option value="contacted" ${l.status === "contacted" ? "selected" : ""}>contacted</option>
                <option value="qualified" ${l.status === "qualified" ? "selected" : ""}>qualified</option>
                <option value="converted" ${l.status === "converted" ? "selected" : ""}>converted</option>
              </select>
            </div>
            <button class="btn btn-sm btn-primary w-100" onclick="simulateHubSpotUpdate(${l.id})">
              <i class="bi bi-lightning-charge me-1"></i>Send HubSpot Webhook Event
            </button>
          </div>
        </div>
      </div>
      <div class="mb-3">
        <div class="small fw-semibold text-uppercase text-muted mb-2">Inquiry &amp; Deduplication History (${l.inquiries.length})</div>
        ${inquiriesHtml}
      </div>
      <div>
        <div class="small fw-semibold text-uppercase text-muted mb-2">Sync Job Attempts (${l.sync_jobs.length})</div>
        ${l.sync_jobs
          .map(
            (j) => `
            <div class="d-flex justify-content-between align-items-center small border rounded px-2 py-1 mb-1">
              <span>${badgeForSync(j.status)} <span class="ms-1 text-muted">attempts: ${j.attempts}/${j.max_attempts}</span></span>
              <span class="text-truncate ms-2" style="max-width:340px;">${escapeHtml(j.last_error || j.result_summary || "")}</span>
            </div>`
          )
          .join("")}
      </div>`;

    document.getElementById("btnSyncLeadNow").onclick = async () => {
      try {
        const res = await api(`/api/leads/${l.id}/sync`, { method: "POST" });
        showToast(res.status === "succeeded" ? "Synced to HubSpot successfully!" : `Sync scheduled retry: ${res.last_error}`, res.status === "succeeded" ? "success" : "warning");
        await openLeadDetail(l.id);
        await refreshCurrentView();
      } catch (err) {
        showToast(err.message, "danger");
      }
    };

    document.getElementById("btnDeleteLead").onclick = async () => {
      if (!confirm(`Delete lead ${l.name}?`)) return;
      try {
        await api(`/api/leads/${l.id}`, { method: "DELETE" });
        leadDetailModal.hide();
        showToast(`Deleted lead ${l.name}`, "secondary");
        await refreshCurrentView();
      } catch (err) {
        showToast(err.message, "danger");
      }
    };

    leadDetailModal.show();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

async function simulateHubSpotUpdate(leadId) {
  try {
    const phone = document.getElementById("simHsPhone").value.trim();
    const status = document.getElementById("simHsStatus").value;
    const evt = await api("/api/webhooks/hubspot/simulate-update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lead_id: leadId, phone, status }),
    });
    showToast(`Webhook ${evt.status}: ${evt.details || ""}`, evt.status === "processed" ? "success" : "info");
    await openLeadDetail(leadId);
    await refreshCurrentView();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

async function toggleOutage(enabled) {
  try {
    await api("/api/sync/outage", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ simulate_outage: enabled }),
    });
    showToast(
      enabled
        ? "Simulated HubSpot outage ENABLED — new syncs will retry with backoff"
        : "HubSpot outage cleared — click 'Retry All' or wait for next backoff tick",
      enabled ? "warning" : "success"
    );
    await refreshCurrentView();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

function toggleOutageFromButton() {
  toggleOutage(!state.outageSimulated);
}

async function processQueueNow() {
  const res = await api("/api/sync/process-now", { method: "POST" });
  showToast(`Processed ${res.processed} due sync job(s).`, "info");
  await refreshCurrentView();
}

async function retryAllFailed() {
  const res = await api("/api/sync/retry-failed", { method: "POST" });
  showToast(`Retried ${res.retried}: ${res.succeeded} succeeded, ${res.failed} failed.`, res.failed ? "warning" : "success");
  await refreshCurrentView();
}

async function retryJob(jobId) {
  const job = await api(`/api/sync/jobs/${jobId}/retry`, { method: "POST" });
  showToast(`Job #${jobId}: ${job.status}`, job.status === "succeeded" ? "success" : "warning");
  await refreshCurrentView();
}

function setFollowUpFilter(btn, filterVal) {
  state.followUpFilter = filterVal;
  btn.parentElement.querySelectorAll(".btn").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  loadFollowUpsView();
}

async function completeFollowUp(taskId) {
  const notes = prompt("Optional completion note:", "Contacted lead and shared demo link.");
  if (notes === null) return;
  try {
    await api(`/api/followups/${taskId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "completed", completion_notes: notes }),
    });
    showToast("Follow-up marked completed!", "success");
    await refreshCurrentView();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

async function toggleRepActive(repId, isActive) {
  try {
    await api(`/api/reps/${repId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_active: isActive }),
    });
    showToast(`Rep marked ${isActive ? "active" : "paused"} in rotation.`, "info");
    await loadRepsView();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

async function importSampleSheet() {
  try {
    const res = await api("/api/integrations/google-sheets/sample", { method: "POST" });
    document.getElementById("sheetsImportResult").innerHTML = `
      <div class="alert alert-success small mb-0">
        <strong>Sample Sheet Imported:</strong> ${res.total_rows} rows &rarr;
        <strong>${res.created} created</strong>, <strong>${res.merged_duplicates} duplicate(s) merged</strong>, ${res.errors} errors.
      </div>`;
    showToast(`Google Sheet synced: ${res.created} new, ${res.merged_duplicates} merged`, "success");
    await loadMetrics();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

async function uploadCsvFile() {
  const input = document.getElementById("csvFileInput");
  if (!input.files.length) {
    showToast("Please select a CSV file first.", "warning");
    return;
  }
  const fd = new FormData();
  fd.append("file", input.files[0]);
  try {
    const res = await api("/api/integrations/google-sheets/csv", { method: "POST", body: fd });
    document.getElementById("sheetsImportResult").innerHTML = `
      <div class="alert alert-info small mb-0">
        <strong>CSV Imported:</strong> ${res.total_rows} rows &rarr;
        <strong>${res.created} created</strong>, <strong>${res.merged_duplicates} merged</strong>, ${res.errors} errors.
      </div>`;
    showToast(`Imported ${res.created} new, ${res.merged_duplicates} merged`, "success");
    await loadMetrics();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

async function syncSheetUrl() {
  const url = document.getElementById("sheetUrlInput").value.trim();
  if (!url) {
    showToast("Enter a published CSV export URL.", "warning");
    return;
  }
  try {
    const res = await api("/api/integrations/google-sheets/url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sheet_csv_url: url }),
    });
    document.getElementById("sheetsImportResult").innerHTML = `
      <div class="alert alert-success small mb-0">
        <strong>Sheet URL Synced:</strong> ${res.created} created, ${res.merged_duplicates} merged, ${res.errors} errors.
      </div>`;
    await loadMetrics();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

// Form Listeners
document.getElementById("newLeadForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = Object.fromEntries(new FormData(e.target).entries());
  try {
    const res = await api("/api/leads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    newLeadModal.hide();
    if (res.action === "created") {
      showToast(`Lead created & assigned to ${res.lead.assigned_rep_name || "pool"}!`, "success");
    } else {
      showToast(`Duplicate detected (${res.matched_by}) — merged into existing record!`, "warning");
    }
    await refreshCurrentView();
  } catch (err) {
    showToast(err.message, "danger");
  }
});

document.getElementById("websiteLeadForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = Object.fromEntries(new FormData(e.target).entries());
  payload.source = "website";
  payload.status = "new";
  try {
    const res = await api("/api/leads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const el = document.getElementById("websiteFormResult");
    if (res.action === "created") {
      el.innerHTML = `<div class="alert alert-success small mb-0"><strong>Created!</strong> Lead #${res.lead.id} assigned to <strong>${escapeHtml(res.lead.assigned_rep_name || "pool")}</strong>. Follow-up &amp; HubSpot sync queued.</div>`;
    } else {
      el.innerHTML = `<div class="alert alert-warning small mb-0"><strong>Duplicate Merged (${escapeHtml(res.matched_by)})!</strong> Linked to existing Lead #${res.lead.id} (${escapeHtml(res.lead.name)}). ${escapeHtml(res.merge_notes || "")}</div>`;
    }
    e.target.reset();
    await loadMetrics();
  } catch (err) {
    showToast(err.message, "danger");
  }
});

document.getElementById("newRepForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = Object.fromEntries(new FormData(e.target).entries());
  try {
    await api("/api/reps", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    newRepModal.hide();
    showToast(`Added ${payload.name} to sales rotation.`, "success");
    await loadRepsView();
  } catch (err) {
    showToast(err.message, "danger");
  }
});

// Sidebar navigation
document.querySelectorAll(".sidebar-nav .nav-link").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});

// Lead filters
["filterSource", "filterStatus", "filterSync", "filterDuplicates"].forEach((id) => {
  document.getElementById(id).addEventListener("change", () => loadLeadsView());
});
let searchDebounce;
document.getElementById("leadSearch").addEventListener("input", () => {
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(() => loadLeadsView(), 200);
});

// Auto-refresh
function startPolling() {
  if (state.timer) clearInterval(state.timer);
  state.timer = setInterval(() => {
    if (document.getElementById("autoRefreshToggle").checked) {
      refreshCurrentView();
    }
  }, 6000);
}

// Initial boot
refreshCurrentView();
startPolling();
