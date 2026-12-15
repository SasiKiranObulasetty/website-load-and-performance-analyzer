(() => {
  const state = {
    activeRunId: null,
    runs: [],
  };

  const el = {
    healthPill: document.getElementById("health-pill"),
    healthText: document.getElementById("health-text"),
    presetButtons: document.getElementById("preset-buttons"),
    form: document.getElementById("benchmark-form"),
    runBtn: document.getElementById("run-btn"),
    runBtnLabel: document.getElementById("run-btn-label"),
    formError: document.getElementById("form-error"),
    activeRunTitle: document.getElementById("active-run-title"),
    activeRunMeta: document.getElementById("active-run-meta"),
    slaBadge: document.getElementById("sla-badge"),
    exportBar: document.getElementById("export-bar"),
    previewMdBtn: document.getElementById("preview-md-btn"),
    kpiRps: document.getElementById("kpi-rps"),
    kpiP50: document.getElementById("kpi-p50"),
    kpiP95: document.getElementById("kpi-p95"),
    kpiP99: document.getElementById("kpi-p99"),
    kpiErr: document.getElementById("kpi-err"),
    kpiErrSub: document.getElementById("kpi-err-sub"),
    kpiDuration: document.getElementById("kpi-duration"),
    latencyBars: document.getElementById("latency-bars"),
    slaChecksList: document.getElementById("sla-checks-list"),
    statusPills: document.getElementById("status-pills"),
    resultsTableBody: document.getElementById("results-table-body"),
    historyTableBody: document.getElementById("history-table-body"),
    refreshHistoryBtn: document.getElementById("refresh-history-btn"),
    mdModal: document.getElementById("md-modal"),
    mdPreviewBody: document.getElementById("md-preview-body"),
    closeMdModal: document.getElementById("close-md-modal"),
  };

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = String(text ?? "");
    return div.innerHTML;
  }

  function showError(msg) {
    el.formError.textContent = msg;
    el.formError.classList.remove("hidden");
  }

  function clearError() {
    el.formError.textContent = "";
    el.formError.classList.add("hidden");
  }

  async function checkHealth() {
    try {
      const res = await fetch("/health");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      el.healthPill.classList.add("ok");
      el.healthPill.classList.remove("down");
      el.healthText.textContent = "Engine Online";
    } catch {
      el.healthPill.classList.add("down");
      el.healthPill.classList.remove("ok");
      el.healthText.textContent = "Engine Offline";
    }
  }

  async function loadPresets() {
    try {
      const res = await fetch("/api/presets");
      if (!res.ok) return;
      const presets = await res.json();
      el.presetButtons.innerHTML = "";
      presets.forEach((preset) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "preset-btn";
        btn.textContent = preset.label;
        btn.title = preset.description || "";
        btn.addEventListener("click", () => applyPreset(preset));
        el.presetButtons.appendChild(btn);
      });
    } catch {
      // Presets are optional convenience helpers.
    }
  }

  function applyPreset(preset) {
    document.getElementById("run-name").value = preset.label || "Preset Run";
    document.getElementById("target-url").value = preset.target_url || "/demo-target";
    document.getElementById("http-method").value = preset.method || "GET";
    document.getElementById("total-requests").value = preset.total_requests ?? 50;
    document.getElementById("concurrency").value = preset.concurrency ?? 10;
    document.getElementById("timeout-seconds").value = preset.timeout_seconds ?? 5.0;
    if (preset.sla) {
      document.getElementById("sla-p95").value = preset.sla.max_p95_ms ?? 250;
      document.getElementById("sla-err").value = preset.sla.max_error_rate_pct ?? 5;
      document.getElementById("sla-rps").value = preset.sla.min_rps ?? 10;
    }
    clearError();
  }

  function setExportButtonsEnabled(enabled) {
    el.exportBar.querySelectorAll("button[data-export]").forEach((btn) => {
      btn.disabled = !enabled;
    });
    el.previewMdBtn.disabled = !enabled;
  }

  function renderRunDetails(run) {
    state.activeRunId = run.id;
    setExportButtonsEnabled(true);

    el.activeRunTitle.textContent = `Run #${run.id}: ${run.name}`;
    el.activeRunMeta.textContent = `${run.method} ${run.target_url} (${run.target_mode}) • ${run.total_requests} requests @ concurrency ${run.concurrency}`;

    el.slaBadge.textContent = run.sla_passed ? "SLA PASS" : "SLA FAIL";
    el.slaBadge.className = `sla-badge ${run.sla_passed ? "sla-pass" : "sla-fail"}`;

    el.kpiRps.textContent = run.rps.toFixed(2);
    el.kpiP50.textContent = `${run.p50_latency_ms.toFixed(2)} ms`;
    el.kpiP95.textContent = `${run.p95_latency_ms.toFixed(2)} ms`;
    el.kpiP99.textContent = `${run.p99_latency_ms.toFixed(2)} ms`;
    el.kpiErr.textContent = `${run.error_rate_pct.toFixed(2)}%`;
    el.kpiErrSub.textContent = `${run.error_count} / ${run.completed_requests} errors`;
    el.kpiDuration.textContent = `${run.total_duration_ms.toFixed(1)} ms`;

    const maxScale = Math.max(run.max_latency_ms, 1);
    const barPoints = [
      { label: "Min", value: run.min_latency_ms, tail: false },
      { label: "p50", value: run.p50_latency_ms, tail: false },
      { label: "Avg", value: run.avg_latency_ms, tail: false },
      { label: "p95", value: run.p95_latency_ms, tail: true },
      { label: "p99", value: run.p99_latency_ms, tail: true },
      { label: "Max", value: run.max_latency_ms, tail: true },
    ];
    el.latencyBars.innerHTML = barPoints
      .map((pt) => {
        const pct = Math.min(100, Math.max(2, (pt.value / maxScale) * 100));
        return `
          <div class="bar-row">
            <span class="bar-label">${pt.label}</span>
            <div class="bar-track"><div class="bar-fill ${pt.tail ? "tail" : ""}" style="width:${pct.toFixed(1)}%"></div></div>
            <span class="bar-val">${pt.value.toFixed(2)} ms</span>
          </div>
        `;
      })
      .join("");

    el.slaChecksList.innerHTML = (run.sla_checks || [])
      .map(
        (chk) => `
        <li>
          <span><code>${escapeHtml(chk.metric)}</code> (${escapeHtml(chk.threshold)})</span>
          <strong style="color:${chk.passed ? "var(--pass)" : "var(--fail)"}">
            ${escapeHtml(chk.actual)} • ${chk.passed ? "PASS" : "FAIL"}
          </strong>
        </li>
      `
      )
      .join("");

    const distEntries = Object.entries(run.status_distribution || {});
    el.statusPills.innerHTML = distEntries.length
      ? distEntries
          .map(([code, count]) => {
            const numeric = Number(code);
            const isOk = !Number.isNaN(numeric) && numeric < 400;
            return `<span class="status-pill ${isOk ? "ok" : "err"}">${escapeHtml(code)}: ${count}</span>`;
          })
          .join("")
      : `<span class="muted">No status distribution recorded.</span>`;

    el.resultsTableBody.innerHTML = `
      <tr>
        <td>${run.completed_requests} / ${run.total_requests}</td>
        <td>${run.min_latency_ms.toFixed(2)}</td>
        <td>${run.avg_latency_ms.toFixed(2)}</td>
        <td>${run.p50_latency_ms.toFixed(2)}</td>
        <td>${run.p95_latency_ms.toFixed(2)}</td>
        <td>${run.p99_latency_ms.toFixed(2)}</td>
        <td>${run.max_latency_ms.toFixed(2)}</td>
        <td>${run.rps.toFixed(2)}</td>
        <td>${run.error_rate_pct.toFixed(2)}%</td>
      </tr>
    `;

    highlightSelectedHistoryRow();
  }

  function highlightSelectedHistoryRow() {
    el.historyTableBody.querySelectorAll("tr[data-run-id]").forEach((tr) => {
      tr.classList.toggle("selected", Number(tr.dataset.runId) === state.activeRunId);
    });
  }

  function renderHistoryTable(runs) {
    state.runs = runs;
    if (!runs.length) {
      el.historyTableBody.innerHTML = `
        <tr><td colspan="9" class="muted center">No benchmark runs recorded yet. Launch one above!</td></tr>
      `;
      return;
    }

    el.historyTableBody.innerHTML = runs
      .map(
        (run) => `
        <tr data-run-id="${run.id}" class="${run.id === state.activeRunId ? "selected" : ""}">
          <td>#${run.id}</td>
          <td>${escapeHtml(run.name)}</td>
          <td><code>${escapeHtml(run.method)} ${escapeHtml(run.target_url)}</code></td>
          <td>${run.total_requests} @ c=${run.concurrency}</td>
          <td>${run.rps.toFixed(1)}</td>
          <td>${run.p50_latency_ms.toFixed(1)} / ${run.p95_latency_ms.toFixed(1)} / ${run.p99_latency_ms.toFixed(1)}</td>
          <td>${run.error_rate_pct.toFixed(1)}%</td>
          <td>
            <span class="sla-badge ${run.sla_passed ? "sla-pass" : "sla-fail"}">
              ${run.sla_passed ? "PASS" : "FAIL"}
            </span>
          </td>
          <td>
            <button type="button" class="btn btn-danger btn-sm delete-run-btn" data-delete-id="${run.id}">Delete</button>
          </td>
        </tr>
      `
      )
      .join("");

    el.historyTableBody.querySelectorAll("tr[data-run-id]").forEach((row) => {
      row.addEventListener("click", async (event) => {
        if (event.target.closest(".delete-run-btn")) return;
        const runId = Number(row.dataset.runId);
        await fetchAndRenderRun(runId);
      });
    });

    el.historyTableBody.querySelectorAll(".delete-run-btn").forEach((btn) => {
      btn.addEventListener("click", async (event) => {
        event.stopPropagation();
        const runId = Number(btn.dataset.deleteId);
        await deleteRun(runId);
      });
    });
  }

  async function fetchRuns({ selectLatestIfEmpty = false } = {}) {
    try {
      const res = await fetch("/api/runs?limit=50");
      if (!res.ok) throw new Error("Failed to fetch run history");
      const runs = await res.json();
      renderHistoryTable(runs);
      if (selectLatestIfEmpty && state.activeRunId === null && runs.length > 0) {
        renderRunDetails(runs[0]);
      }
    } catch (err) {
      el.historyTableBody.innerHTML = `
        <tr><td colspan="9" class="muted center">${escapeHtml(err.message)}</td></tr>
      `;
    }
  }

  async function fetchAndRenderRun(runId) {
    const res = await fetch(`/api/runs/${runId}`);
    if (!res.ok) return;
    const run = await res.json();
    renderRunDetails(run);
  }

  async function deleteRun(runId) {
    const res = await fetch(`/api/runs/${runId}`, { method: "DELETE" });
    if (!res.ok) return;
    if (state.activeRunId === runId) {
      state.activeRunId = null;
      setExportButtonsEnabled(false);
    }
    await fetchRuns({ selectLatestIfEmpty: true });
  }

  el.form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError();

    let parsedHeaders = {};
    const rawHeaders = document.getElementById("custom-headers").value.trim();
    if (rawHeaders) {
      try {
        parsedHeaders = JSON.parse(rawHeaders);
        if (typeof parsedHeaders !== "object" || Array.isArray(parsedHeaders) || parsedHeaders === null) {
          throw new Error("Headers must be a JSON object.");
        }
      } catch (err) {
        showError(`Invalid Headers JSON: ${err.message}`);
        return;
      }
    }

    const rawBody = document.getElementById("request-body").value;
    const payload = {
      name: document.getElementById("run-name").value.trim(),
      target_url: document.getElementById("target-url").value.trim(),
      method: document.getElementById("http-method").value,
      total_requests: Number(document.getElementById("total-requests").value),
      concurrency: Number(document.getElementById("concurrency").value),
      timeout_seconds: Number(document.getElementById("timeout-seconds").value),
      headers: parsedHeaders,
      body: rawBody.length > 0 ? rawBody : null,
      sla: {
        max_p95_ms: Number(document.getElementById("sla-p95").value),
        max_error_rate_pct: Number(document.getElementById("sla-err").value),
        min_rps: Number(document.getElementById("sla-rps").value),
      },
    };

    el.runBtn.disabled = true;
    el.runBtnLabel.textContent = "Running Load Test...";

    try {
      const res = await fetch("/api/benchmarks/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = await res.json();
      if (!res.ok) {
        const msg = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
        showError(`Request rejected (${res.status}): ${msg}`);
        return;
      }

      renderRunDetails(data);
      await fetchRuns();
    } catch (err) {
      showError(`Benchmark request failed: ${err.message}`);
    } finally {
      el.runBtn.disabled = false;
      el.runBtnLabel.textContent = "Run Benchmark";
    }
  });

  el.exportBar.querySelectorAll("button[data-export]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!state.activeRunId) return;
      const fmt = btn.dataset.export;
      window.location.href = `/api/runs/${state.activeRunId}/export?format=${encodeURIComponent(fmt)}`;
    });
  });

  el.previewMdBtn.addEventListener("click", async () => {
    if (!state.activeRunId) return;
    const res = await fetch(`/api/runs/${state.activeRunId}/export?format=markdown`);
    if (!res.ok) return;
    el.mdPreviewBody.textContent = await res.text();
    el.mdModal.classList.remove("hidden");
  });

  el.closeMdModal.addEventListener("click", () => {
    el.mdModal.classList.add("hidden");
  });

  el.mdModal.addEventListener("click", (event) => {
    if (event.target === el.mdModal) {
      el.mdModal.classList.add("hidden");
    }
  });

  el.refreshHistoryBtn.addEventListener("click", () => fetchRuns());

  // Initialize dashboard
  checkHealth();
  loadPresets();
  fetchRuns({ selectLatestIfEmpty: true });
})();
