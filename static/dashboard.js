let allJobs = [];
let activeFilter = "all";

function esc(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function isHealthcare(job) {
  const blob = `${job.company} ${job.role}`.toLowerCase();
  return [
    "health", "athena", "optum", "citiustech", "philips", "epic",
    "cerner", "teladoc", "flatiron", "tempus", "oscar", "cedar",
    "komodo", "clinical", "ehr", "medical", "diagnostic", "included"
  ].some((k) => blob.includes(k));
}

function updateKPIs(jobs) {
  const total = jobs.length;
  const hc = jobs.filter(isHealthcare).length;
  const packs = jobs.filter((j) => j.pack_exists).length;
  const scores = jobs.map((j) => parseInt(j.match_score, 10)).filter((n) => !isNaN(n));
  const avg = scores.length ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : 0;

  document.getElementById("kpi-total").textContent = total;
  document.getElementById("kpi-hc").textContent = hc;
  document.getElementById("kpi-score").textContent = `${avg}%`;
  document.getElementById("kpi-packs").textContent = packs;
}

function renderTable() {
  const tbody = document.getElementById("jobs-tbody");
  const query = (document.getElementById("search-box").value || "").trim().toLowerCase();

  const filtered = allJobs.filter((j) => {
    const matchText =
      !query ||
      (j.company || "").toLowerCase().includes(query) ||
      (j.role || "").toLowerCase().includes(query) ||
      (j.status || "").toLowerCase().includes(query);
    if (!matchText) return false;

    if (activeFilter === "healthcare") return isHealthcare(j);
    if (activeFilter === "ready") return (j.status || "").toLowerCase().includes("ready");
    if (activeFilter === "applied") return (j.status || "").toLowerCase().includes("applied");
    if (activeFilter === "interview") return (j.status || "").toLowerCase().includes("interview");
    return true;
  });

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No matching jobs found. Click <b>Discover Live Jobs</b> to pull fresh openings.</td></tr>`;
    return;
  }

  const statuses = [
    "Resume & Pack Ready",
    "Resume Ready - Click Apply",
    "Applied - Awaiting Response",
    "Interview Scheduled",
    "Assessment / Task",
    "Offer",
    "Rejected"
  ];

  tbody.innerHTML = filtered
    .map((j) => {
      const score = j.match_score ? `${esc(j.match_score)}%` : "—";
      const pdfBtn = j.pdf_exists
        ? `<a href="/download/${encodeURIComponent(j.pdf_filename)}" class="btn btn-emerald btn-sm">PDF</a>`
        : `<span style="color:#64748b;font-size:12px;">No PDF</span>`;

      const packBtn = j.pack_exists
        ? `<button type="button" class="btn btn-ghost btn-sm pack-open-btn" data-pack="${esc(j.pack_filename)}" data-title="${esc(j.company)} — ${esc(j.role)}">DM &amp; Cover Letter</button>`
        : "";

      const applyBtn = (j.job_url || "").startsWith("http")
        ? `<a href="${esc(j.job_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">Apply &rarr;</a>`
        : `<span style="color:#64748b;font-size:12px;">Local Test</span>`;

      const opts = statuses
        .map((st) => `<option value="${esc(st)}" ${j.status === st ? "selected" : ""}>${esc(st)}</option>`)
        .join("");

      const hcTag = isHealthcare(j)
        ? `<span style="margin-left:6px;font-size:10.5px;background:rgba(16,185,129,0.16);color:#34d399;padding:2px 6px;border-radius:4px;">P1 Healthcare</span>`
        : "";

      return `<tr>
        <td>
          <div class="company-name">${esc(j.company)}${hcTag}</div>
          <div class="role-name">${esc(j.role)}</div>
        </td>
        <td><span class="score-badge">${score}</span></td>
        <td>
          <select class="status-select" data-company="${esc(j.company)}">
            ${opts}
          </select>
        </td>
        <td><div class="row-actions">${pdfBtn}${packBtn}</div></td>
        <td>${applyBtn}</td>
      </tr>`;
    })
    .join("");
}

async function loadJobs() {
  try {
    const res = await fetch("/api/jobs");
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    const data = await res.json();
    allJobs = data.jobs || [];
    updateKPIs(allJobs);
    renderTable();
  } catch (err) {
    console.error("Failed to load jobs:", err);
  }
}

async function openPackModal(packFilename, title) {
  const modal = document.getElementById("pack-modal");
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-dm").textContent = "Loading...";
  document.getElementById("modal-cl").textContent = "Loading...";
  document.getElementById("modal-prep").innerHTML = "";
  modal.classList.add("open");

  try {
    const res = await fetch(`/api/pack/${encodeURIComponent(packFilename)}`);
    if (!res.ok) throw new Error("Pack not found");
    const data = await res.json();
    document.getElementById("modal-dm").textContent = data.linkedin_dm || "Not available";
    document.getElementById("modal-cl").textContent = data.cover_letter || "Not available";
    const prepList = document.getElementById("modal-prep");
    (data.prep_points || []).forEach((pt) => {
      const li = document.createElement("li");
      li.textContent = pt;
      prepList.appendChild(li);
    });
  } catch (err) {
    document.getElementById("modal-dm").textContent = "Could not load outreach pack.";
  }
}

async function updateJobStatus(company, newStatus) {
  try {
    await fetch("/api/status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ company, status: newStatus })
    });
  } catch (err) {
    console.error("Status update failed:", err);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadJobs();

  document.getElementById("search-box").addEventListener("input", renderTable);

  document.querySelectorAll(".pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".pill").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      activeFilter = btn.dataset.filter;
      renderTable();
    });
  });

  document.getElementById("jobs-tbody").addEventListener("click", (e) => {
    const btn = e.target.closest(".pack-open-btn");
    if (btn) {
      openPackModal(btn.dataset.pack, btn.dataset.title);
    }
  });

  document.getElementById("jobs-tbody").addEventListener("change", (e) => {
    if (e.target.classList.contains("status-select")) {
      updateJobStatus(e.target.dataset.company, e.target.value);
    }
  });

  document.getElementById("modal-close").addEventListener("click", () => {
    document.getElementById("pack-modal").classList.remove("open");
  });

  document.getElementById("pack-modal").addEventListener("click", (e) => {
    if (e.target.id === "pack-modal") {
      e.target.classList.remove("open");
    }
  });

  document.getElementById("copy-dm-btn").addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById("modal-dm").textContent);
    document.getElementById("copy-dm-btn").textContent = "Copied!";
    setTimeout(() => (document.getElementById("copy-dm-btn").textContent = "Copy DM"), 1500);
  });

  document.getElementById("copy-cl-btn").addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById("modal-cl").textContent);
    document.getElementById("copy-cl-btn").textContent = "Copied!";
    setTimeout(() => (document.getElementById("copy-cl-btn").textContent = "Copy Letter"), 1500);
  });
});
