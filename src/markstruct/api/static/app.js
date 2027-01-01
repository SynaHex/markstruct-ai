(() => {
  "use strict";

  const THEME_KEY = "markstruct_theme_v2";
  const RING_CIRCUMFERENCE = 2 * Math.PI * 52;

  const state = {
    files: [],
    results: [],
    activeIndex: 0,
    mode: "preserve",
    editedMarkdown: {},
  };

  function safeIcons() {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function escapeHtml(str) {
    return String(str)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function renderSafeInline(text) {
    let out = escapeHtml(text);
    out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    out = out.replace(/~~([^~]+)~~/g, "<del>$1</del>");
    out = out.replace(
      /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
    );
    return out;
  }

  function isTableSep(line) {
    const cleaned = line.trim().replace(/^\||\|$/g, "");
    return cleaned.includes("-") && /^[\s:\-|]+$/.test(cleaned);
  }

  function splitTableRow(line) {
    let cleaned = line.trim();
    if (cleaned.startsWith("|")) cleaned = cleaned.slice(1);
    if (cleaned.endsWith("|")) cleaned = cleaned.slice(0, -1);
    return cleaned.split("|").map((c) => c.trim());
  }

  function renderSafeMarkdown(md) {
    let body = md || "";
    if (body.startsWith("---\n")) {
      const idx = body.indexOf("\n---\n", 4);
      if (idx !== -1) body = body.slice(idx + 5);
    }
    const lines = body.split(/\r?\n/);
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const trimmed = lines[i].trim();
      if (!trimmed) { i++; continue; }

      if (trimmed.startsWith("```") || trimmed.startsWith("~~~")) {
        const fence = trimmed.slice(0, 3);
        const lang = trimmed.slice(3).trim();
        i++;
        const buf = [];
        while (i < lines.length && !lines[i].trim().startsWith(fence)) {
          buf.push(lines[i]);
          i++;
        }
        i++;
        const label = lang ? `<div style="font-size:0.68rem;color:var(--text-muted);margin-bottom:0.2rem;">${escapeHtml(lang)}</div>` : "";
        out.push(`${label}<pre><code>${escapeHtml(buf.join("\n"))}</code></pre>`);
        continue;
      }

      if (trimmed.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        const headers = splitTableRow(lines[i]);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim()) {
          rows.push(splitTableRow(lines[i]));
          i++;
        }
        const thead = `<thead><tr>${headers.map((h) => `<th>${renderSafeInline(h)}</th>`).join("")}</tr></thead>`;
        const tbody = `<tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${renderSafeInline(c)}</td>`).join("")}</tr>`).join("")}</tbody>`;
        out.push(`<table>${thead}${tbody}</table>`);
        continue;
      }

      if (/^#{1,6}\s+/.test(trimmed)) {
        const level = trimmed.match(/^#+/)[0].length;
        out.push(`<h${level}>${renderSafeInline(trimmed.slice(level).trim())}</h${level}>`);
        i++;
        continue;
      }

      if (/^(?:---+|\*\*\*+|___+)$/.test(trimmed)) {
        out.push("<hr>");
        i++;
        continue;
      }

      if (trimmed.startsWith(">")) {
        const q = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          q.push(renderSafeInline(lines[i].trim().replace(/^>\s?/, "")));
          i++;
        }
        out.push(`<blockquote>${q.join("<br>")}</blockquote>`);
        continue;
      }

      if (/^[-*+]\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^[-*+]\s+/.test(lines[i].trim())) {
          const raw = lines[i].trim().replace(/^[-*+]\s+/, "");
          const task = raw.match(/^\[([ xX])\]\s+(.*)$/);
          if (task) {
            const checked = task[1].toLowerCase() === "x" ? "checked" : "";
            items.push(`<li class="task-item"><input type="checkbox" disabled ${checked}> ${renderSafeInline(task[2])}</li>`);
          } else {
            items.push(`<li>${renderSafeInline(raw)}</li>`);
          }
          i++;
        }
        out.push(`<ul>${items.join("")}</ul>`);
        continue;
      }

      if (/^\d+\.\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(`<li>${renderSafeInline(lines[i].trim().replace(/^\d+\.\s+/, ""))}</li>`);
          i++;
        }
        out.push(`<ol>${items.join("")}</ol>`);
        continue;
      }

      out.push(`<p>${renderSafeInline(trimmed)}</p>`);
      i++;
    }
    return out.join("\n");
  }

  function showToast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    const toast = document.createElement("div");
    toast.className = "toast";
    const iconName = type === "success" ? "check-circle" : type === "error" ? "alert-circle" : "info";
    const color = type === "success" ? "var(--success)" : type === "error" ? "var(--error)" : "var(--accent-primary)";
    toast.innerHTML = `<i data-lucide="${iconName}" style="width:16px;height:16px;color:${color}"></i><span>${escapeHtml(message)}</span>`;
    container.appendChild(toast);
    safeIcons();
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 0.3s";
      setTimeout(() => toast.remove(), 300);
    }, 2800);
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function updateWordCount() {
    const text = document.getElementById("markdownEditor").value;
    const words = text.trim() ? text.trim().split(/\s+/).length : 0;
    document.getElementById("wordCount").textContent = `${words} words · ${text.length} chars`;
  }

  function setExportEnabled(enabled) {
    ["exportMd", "exportJson", "exportZip", "copyMarkdown"].forEach((id) => {
      document.getElementById(id).disabled = !enabled;
    });
    document.getElementById("batchDownloadZip").disabled = state.files.length === 0;
    document.getElementById("batchClear").disabled = state.files.length === 0;
  }

  function renderQualityDashboard(res) {
    const arc = document.getElementById("scoreArc");
    const scoreEl = document.getElementById("qualityScore");
    const checkList = document.getElementById("checkList");
    const warnEl = document.getElementById("warningsContainer");

    if (!res) {
      scoreEl.textContent = "—";
      arc.style.strokeDashoffset = RING_CIRCUMFERENCE;
      checkList.innerHTML = '<p style="font-size:0.8rem;color:var(--text-muted);">Run a conversion to view all 10 deterministic quality checks.</p>';
      warnEl.innerHTML = "";
      return;
    }

    const score = res.report.quality_score;
    const offset = RING_CIRCUMFERENCE - (Math.max(0, Math.min(100, score)) / 100) * RING_CIRCUMFERENCE;
    arc.style.strokeDashoffset = offset;
    arc.style.stroke = score >= 85 ? "var(--success)" : score >= 60 ? "var(--warning)" : "var(--error)";
    scoreEl.textContent = Math.round(score);

    const warnings = res.report.warnings || [];
    warnEl.innerHTML = warnings.map((w) => `<div class="warning-banner">${escapeHtml(w)}</div>`).join("");

    checkList.innerHTML = (res.report.checks || [])
      .map((chk) => {
        const icon = chk.status === "pass" ? "check-circle" : chk.status === "warn" ? "alert-triangle" : "x-circle";
        return `<div class="check-item ${escapeHtml(chk.status)}">
          <span class="check-name"><i data-lucide="${icon}" style="width:14px;height:14px;"></i> ${escapeHtml(chk.name.replaceAll("_", " "))}</span>
          <span class="check-meta">${escapeHtml(chk.message)}</span>
          <span class="check-score">${Math.round(chk.score)}</span>
        </div>`;
      })
      .join("");
    safeIcons();
  }

  function renderYamlInspector(res) {
    const structured = document.getElementById("yamlStructured");
    const raw = document.getElementById("yamlRawEditor");
    const applyBtn = document.getElementById("applyMetaBtn");

    if (!res) {
      structured.innerHTML = '<p style="font-size:0.8rem;color:var(--text-muted);">Convert a file to inspect and edit extracted YAML metadata fields and provenance.</p>';
      raw.value = "";
      applyBtn.classList.add("hidden");
      return;
    }

    applyBtn.classList.remove("hidden");
    raw.value = res.yaml_front_matter || "";

    const fields = ["title", "author", "document_type", "source_format", "language", "description", "tags", "version"];
    const meta = res.metadata || {};
    const prov = res.metadata_provenance || {};

    structured.innerHTML = fields
      .map((key) => {
        const val = Array.isArray(meta[key]) ? meta[key].join(", ") : meta[key] ?? "";
        const p = prov[key] || "";
        const pTag = p ? `<span class="provenance-tag ${escapeHtml(p)}">${escapeHtml(p.replaceAll("_", " "))}</span>` : "";
        return `<div class="yaml-field" data-provenance="${escapeHtml(p)}">
          <span class="field-key">${escapeHtml(key)}</span>
          <input type="text" class="field-value" data-meta-key="${escapeHtml(key)}" value="${escapeHtml(val)}" placeholder="—" />
          ${pTag}
        </div>`;
      })
      .join("");
  }

  function renderBatchQueue() {
    const queue = document.getElementById("batchQueue");
    document.getElementById("batchCountBadge").textContent = `${state.files.length} file${state.files.length === 1 ? "" : "s"}`;

    if (!state.files.length) {
      queue.innerHTML = '<p style="font-size:0.8rem;color:var(--text-muted);">Upload multiple files to convert and inspect them here.</p>';
      return;
    }

    queue.innerHTML = state.files
      .map((file, idx) => {
        const res = state.results.find((r) => r.filename === file.name);
        const activeCls = state.results[state.activeIndex]?.filename === file.name ? " active" : "";
        const pill = res ? '<span class="status-pill done">Done</span>' : '<span class="status-pill queued">Queued</span>';
        const score = res ? `<span class="check-score">${Math.round(res.report.quality_score)}</span>` : "";
        return `<div class="batch-item${activeCls}" data-batch-idx="${idx}">
          <span class="file-name">${escapeHtml(file.name)}</span>
          ${pill}
          ${score}
        </div>`;
      })
      .join("");

    queue.querySelectorAll("[data-batch-idx]").forEach((row) => {
      row.addEventListener("click", () => {
        const file = state.files[Number(row.dataset.batchIdx)];
        const rIdx = state.results.findIndex((r) => r.filename === file.name);
        if (rIdx >= 0) {
          state.activeIndex = rIdx;
          renderActiveResult();
        }
      });
    });
  }

  function renderActiveResult() {
    const res = state.results[state.activeIndex];
    if (!res) {
      setExportEnabled(false);
      renderQualityDashboard(null);
      renderYamlInspector(null);
      renderBatchQueue();
      return;
    }

    const md = state.editedMarkdown[res.filename] ?? res.markdown;
    const editor = document.getElementById("markdownEditor");
    editor.value = md;
    document.getElementById("markdownPreview").innerHTML = renderSafeMarkdown(md);
    updateWordCount();

    document.getElementById("fileDetails").classList.remove("hidden");
    document.getElementById("fileName").textContent = res.filename;
    document.getElementById("fileSize").textContent = `${(res.report.source_size_bytes / 1024).toFixed(1)} KB`;
    document.getElementById("fileFormat").textContent = res.detection.detected_format.toUpperCase();
    const pct = Math.round((res.detection.confidence || 0) * 100);
    const tier = pct >= 85 ? "high" : pct >= 60 ? "medium" : "low";
    document.getElementById("fileConfidence").innerHTML = `<span class="confidence ${tier}">● ${pct}% ${tier}</span>`;
    document.getElementById("fileClassification").textContent = (res.report.detected_type || "general").replaceAll("_", " ");
    document.getElementById("fileExtensionCheck").textContent = res.detection.extension_mismatch ? "⚠ Mismatch" : "✓ Match";
    document.getElementById("convertTime").textContent = `Converted in ${res.report.processing_time_ms.toFixed(1)} ms`;

    renderYamlInspector(res);
    renderQualityDashboard(res);
    renderBatchQueue();
    setExportEnabled(true);
  }

  async function convertAll(customMetaOverride = null) {
    if (!state.files.length) {
      showToast("Upload a file or click Load sample first", "info");
      return;
    }

    const convertBtn = document.getElementById("convertBtn");
    convertBtn.disabled = true;
    convertBtn.innerHTML = '<span class="spinner"></span> Converting…';

    const newResults = [];
    const errors = [];

    for (const file of state.files) {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("mode", state.mode);
      fd.append("profile", document.getElementById("profileSelect").value);
      fd.append("include_front_matter", String(document.getElementById("frontMatterToggle").checked));
      const override = document.getElementById("formatOverride").value;
      if (override) fd.append("format_override", override);
      if (document.getElementById("profileSelect").value === "custom") {
        fd.append("custom_template", document.getElementById("customTemplate").value);
      }
      if (customMetaOverride) {
        fd.append("custom_metadata", JSON.stringify(customMetaOverride));
      }

      try {
        const resp = await fetch("/convert", { method: "POST", body: fd });
        const payload = await resp.json();
        if (!resp.ok) {
          errors.push(`${file.name}: ${payload.detail || "Conversion failed"}`);
        } else {
          newResults.push(payload);
        }
      } catch (err) {
        errors.push(`${file.name}: ${err.message}`);
      }
    }

    state.results = newResults;
    state.activeIndex = 0;
    state.editedMarkdown = {};

    convertBtn.disabled = false;
    convertBtn.innerHTML = '<i data-lucide="zap"></i> Convert to Markdown';
    safeIcons();

    if (errors.length) showToast(errors[0], "error");
    if (newResults.length) {
      showToast(`Converted ${newResults.length} file${newResults.length === 1 ? "" : "s"}`, "success");
    }
    renderActiveResult();
  }

  async function loadSample(sampleName) {
    try {
      const resp = await fetch(`/samples/${encodeURIComponent(sampleName)}`);
      if (!resp.ok) throw new Error("Sample not found");
      const blob = await resp.blob();
      state.files = [new File([blob], sampleName, { type: blob.type || "text/plain" })];
      await convertAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function initBackend() {
    const statusBadge = document.getElementById("backendStatus");
    const statusText = document.getElementById("backendStatusText");

    try {
      const [healthResp, formatsResp, samplesResp] = await Promise.all([
        fetch("/health"),
        fetch("/formats"),
        fetch("/samples"),
      ]);
      if (healthResp.ok) {
        const health = await healthResp.json();
        document.getElementById("appVersion").textContent = `v${health.version}`;
        statusText.textContent = "Backend connected";
        statusBadge.classList.remove("offline");
      } else {
        throw new Error("Health failed");
      }

      if (formatsResp.ok) {
        const formats = await formatsResp.json();
        document.getElementById("formatsBadge").textContent = `${formats.length} formats`;
        document.getElementById("formatOverride").innerHTML =
          '<option value="">Auto-detect</option>' +
          formats.map((f) => `<option value="${escapeHtml(f)}">${escapeHtml(f.toUpperCase())}</option>`).join("");
      }

      if (samplesResp.ok) {
        const samples = await samplesResp.json();
        const container = document.getElementById("sampleChips");
        container.innerHTML = samples.length
          ? samples.map((s) => `<button type="button" class="sample-chip" data-sample="${escapeHtml(s)}">${escapeHtml(s)}</button>`).join("")
          : '<span style="font-size:0.8rem;color:var(--text-muted);">No samples found.</span>';
        container.querySelectorAll("[data-sample]").forEach((btn) => {
          btn.addEventListener("click", () => loadSample(btn.dataset.sample));
        });
        document.getElementById("sampleBtn").addEventListener("click", (e) => {
          e.stopPropagation();
          if (samples.length) loadSample(samples[0]);
        });
      }
    } catch {
      statusText.textContent = "Backend offline";
      statusBadge.classList.add("offline");
    }
  }

  // ===== THEME =====
  const html = document.documentElement;
  const savedTheme = localStorage.getItem(THEME_KEY) || "dark";
  html.setAttribute("data-theme", savedTheme);
  document.getElementById("themeIcon").setAttribute("data-lucide", savedTheme === "dark" ? "moon" : "sun");
  document.getElementById("themeToggle").addEventListener("click", () => {
    const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
    html.setAttribute("data-theme", next);
    localStorage.setItem(THEME_KEY, next);
    document.getElementById("themeIcon").setAttribute("data-lucide", next === "dark" ? "moon" : "sun");
    safeIcons();
  });

  // ===== SIDEBAR & NAV =====
  const appEl = document.getElementById("app");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  document.getElementById("sidebarToggle").addEventListener("click", () => {
    if (window.innerWidth <= 768) {
      appEl.classList.toggle("sidebar-open");
    } else {
      appEl.classList.toggle("sidebar-collapsed");
    }
  });
  sidebarBackdrop.addEventListener("click", () => {
    appEl.classList.remove("sidebar-open");
  });
  document.querySelectorAll(".nav-item[data-view]").forEach((item) => {
    item.addEventListener("click", () => {
      document.querySelectorAll(".nav-item[data-view]").forEach((i) => i.classList.remove("active"));
      item.classList.add("active");
      appEl.classList.remove("sidebar-open");
      const view = item.dataset.view;
      document.getElementById("workspaceTitle").textContent =
        view === "batch" ? "Batch Queue" : "Document Workspace";
      const target = document.getElementById(`section-${view}`);
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });

  // ===== UPLOAD =====
  const fileInput = document.getElementById("fileInput");
  const uploadArea = document.getElementById("uploadArea");
  uploadArea.addEventListener("click", () => fileInput.click());
  document.getElementById("browseBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    fileInput.click();
  });
  uploadArea.addEventListener("dragover", (e) => { e.preventDefault(); uploadArea.classList.add("drag-over"); });
  uploadArea.addEventListener("dragleave", () => uploadArea.classList.remove("drag-over"));
  uploadArea.addEventListener("drop", (e) => {
    e.preventDefault();
    uploadArea.classList.remove("drag-over");
    if (e.dataTransfer.files.length) {
      state.files = Array.from(e.dataTransfer.files);
      convertAll();
    }
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files.length) {
      state.files = Array.from(fileInput.files);
      convertAll();
    }
  });

  // ===== CONTROLS =====
  function maybeAutoReconvert() {
    if (document.getElementById("autoConvertToggle").checked && state.files.length) {
      convertAll();
    }
  }

  document.querySelectorAll("#modeControl button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#modeControl button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mode = btn.dataset.mode;
      const badge = document.getElementById("processingBadge");
      if (state.mode === "ai_enhanced") {
        badge.innerHTML = '<i data-lucide="sparkles" style="width:12px;height:12px;"></i> AI Enhanced (opt-in)';
        badge.style.color = "var(--warning)";
      } else {
        badge.innerHTML = '<i data-lucide="shield-check" style="width:12px;height:12px;"></i> Private · No external AI';
        badge.style.color = "var(--accent-secondary)";
      }
      safeIcons();
      maybeAutoReconvert();
    });
  });

  document.getElementById("profileSelect").addEventListener("change", (e) => {
    document.getElementById("profileBadge").textContent = e.target.options[e.target.selectedIndex].text;
    document.getElementById("customTemplateGroup").classList.toggle("hidden", e.target.value !== "custom");
    maybeAutoReconvert();
  });
  document.getElementById("formatOverride").addEventListener("change", maybeAutoReconvert);
  document.getElementById("frontMatterToggle").addEventListener("change", maybeAutoReconvert);
  document.getElementById("convertBtn").addEventListener("click", () => convertAll());

  document.getElementById("resetBtn").addEventListener("click", () => {
    state.files = [];
    state.results = [];
    state.editedMarkdown = {};
    fileInput.value = "";
    document.getElementById("fileDetails").classList.add("hidden");
    document.getElementById("markdownEditor").value = "";
    document.getElementById("markdownPreview").innerHTML = "";
    document.getElementById("convertTime").textContent = "";
    updateWordCount();
    renderActiveResult();
    showToast("Workspace reset", "info");
  });

  // ===== EDITOR & TABS =====
  document.getElementById("markdownEditor").addEventListener("input", () => {
    const val = document.getElementById("markdownEditor").value;
    const res = state.results[state.activeIndex];
    if (res) state.editedMarkdown[res.filename] = val;
    document.getElementById("markdownPreview").innerHTML = renderSafeMarkdown(val);
    updateWordCount();
  });

  document.querySelectorAll("#viewTabs button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#viewTabs button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const view = btn.dataset.view;
      const split = document.getElementById("workspaceSplit");
      const ep = document.getElementById("editorPane");
      const pp = document.getElementById("previewPane");
      split.classList.toggle("single", view !== "split");
      ep.style.display = view === "preview" ? "none" : "flex";
      pp.style.display = view === "source" ? "none" : "flex";
    });
  });

  document.querySelectorAll("#yamlTabs button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#yamlTabs button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const mode = btn.dataset.yaml;
      document.getElementById("yamlStructured").style.display = mode === "structured" ? "grid" : "none";
      document.getElementById("yamlRaw").style.display = mode === "raw" ? "block" : "none";
    });
  });

  document.getElementById("applyMetaBtn").addEventListener("click", () => {
    const customMeta = {};
    document.querySelectorAll("#yamlStructured [data-meta-key]").forEach((inp) => {
      const k = inp.dataset.metaKey;
      const v = inp.value.trim();
      if (!v) return;
      customMeta[k] = k === "tags" ? v.split(",").map((t) => t.trim()).filter(Boolean) : v;
    });
    convertAll(customMeta);
  });

  // ===== EXPORTS =====
  async function downloadZip() {
    if (!state.files.length) return;
    const fd = new FormData();
    state.files.forEach((f) => fd.append("files", f));
    fd.append("mode", state.mode);
    fd.append("profile", document.getElementById("profileSelect").value);
    fd.append("include_front_matter", String(document.getElementById("frontMatterToggle").checked));
    try {
      const resp = await fetch("/convert/zip", { method: "POST", body: fd });
      if (!resp.ok) throw new Error("ZIP export failed");
      const blob = await resp.blob();
      downloadBlob(blob, "markstruct_export.zip");
      showToast("Downloaded markstruct_export.zip", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("exportMd").addEventListener("click", () => {
    const res = state.results[state.activeIndex];
    if (!res) return;
    const md = state.editedMarkdown[res.filename] ?? res.markdown;
    downloadBlob(new Blob([md], { type: "text/markdown;charset=utf-8" }), res.output_filename);
    showToast(`Downloaded ${res.output_filename}`, "success");
  });
  document.getElementById("exportJson").addEventListener("click", () => {
    const res = state.results[state.activeIndex];
    if (!res) return;
    const stem = res.output_filename.replace(/\.md$/i, "");
    downloadBlob(new Blob([JSON.stringify(res.report, null, 2)], { type: "application/json" }), `${stem}_report.json`);
    showToast(`Downloaded ${stem}_report.json`, "success");
  });
  document.getElementById("exportZip").addEventListener("click", downloadZip);
  document.getElementById("batchDownloadZip").addEventListener("click", downloadZip);
  document.getElementById("batchClear").addEventListener("click", () => {
    state.files = [];
    state.results = [];
    state.editedMarkdown = {};
    fileInput.value = "";
    renderActiveResult();
    showToast("Queue cleared", "info");
  });
  document.getElementById("copyMarkdown").addEventListener("click", () => {
    const res = state.results[state.activeIndex];
    if (!res) return;
    const md = state.editedMarkdown[res.filename] ?? res.markdown;
    navigator.clipboard.writeText(md)
      .then(() => showToast("Markdown copied to clipboard", "success"))
      .catch(() => showToast("Copy failed — copy from editor", "error"));
  });
  // ===== INIT =====
  safeIcons();
  initBackend();
})();
