let allJobs = [];
let activeFilter = "all";
let activeSort = "newest";
let activeView = "list";

const AVATAR_GRADIENTS = [
  "linear-gradient(135deg,#2563eb,#0ea5e9)",
  "linear-gradient(135deg,#059669,#10b981)",
  "linear-gradient(135deg,#7c3aed,#6366f1)",
  "linear-gradient(135deg,#d97706,#f59e0b)",
  "linear-gradient(135deg,#db2777,#ec4899)"
];

function esc(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function initials(name) {
  const parts = String(name || "?").trim().split(/\s+/);
  return ((parts[0]?.[0] || "") + (parts[1]?.[0] || parts[0]?.[1] || "")).toUpperCase();
}

function avatarColor(name) {
  let hash = 0;
  for (let i = 0; i < name.length; i++) hash = (hash * 31 + name.charCodeAt(i)) % AVATAR_GRADIENTS.length;
  return AVATAR_GRADIENTS[Math.abs(hash) % AVATAR_GRADIENTS.length];
}

function showToast(msg, type = "info") {
  const box = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

function isHealthcare(job) {
  const blob = `${job.company} ${job.role}`.toLowerCase();
  return [
    "health", "athena", "optum", "citiustech", "philips", "epic",
    "cerner", "teladoc", "flatiron", "tempus", "oscar", "cedar",
    "komodo", "clinical", "ehr", "medical", "diagnostic", "included"
  ].some((k) => blob.includes(k));
}

function getFilteredJobs() {
  const query = (document.getElementById("search-box").value || "").trim().toLowerCase();
  let list = allJobs.filter((j) => {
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

  if (activeSort === "score") {
    list = [...list].sort((a, b) => (parseInt(b.match_score, 10) || 0) - (parseInt(a.match_score, 10) || 0));
  } else if (activeSort === "company") {
    list = [...list].sort((a, b) => (a.company || "").localeCompare(b.company || ""));
  }
  return list;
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

function renderList(filtered) {
  const tbody = document.getElementById("jobs-tbody");
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No matching jobs found. Click <b>Discover Live Jobs</b> to pull fresh 0–3 yr roles.</td></tr>`;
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
      const scoreNum = parseInt(j.match_score, 10) || 85;
      const hcTag = isHealthcare(j) ? `<span class="tag-hc">Healthcare P1</span>` : "";
      const opts = statuses
        .map((st) => `<option value="${esc(st)}" ${j.status === st ? "selected" : ""}>${esc(st)}</option>`)
        .join("");

      const inspectBtn = `<button type="button" class="btn btn-ghost btn-sm open-drawer-btn"
          data-company="${esc(j.company)}" data-role="${esc(j.role)}"
          data-pdf="${j.pdf_exists ? esc(j.pdf_filename) : ""}"
          data-pack="${j.pack_exists ? esc(j.pack_filename) : ""}">
          ${j.pack_exists ? "Preview PDF &amp; Pack" : "Preview PDF"}
        </button>`;

      const applyBtn = (j.job_url || "").startsWith("http")
        ? `<a href="${esc(j.job_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">Apply &rarr;</a>`
        : `<span style="color:var(--muted);font-size:12px;">—</span>`;

      return `<tr>
        <td>
          <div class="job-cell">
            <div class="co-avatar" style="background:${avatarColor(j.company)}">${esc(initials(j.company))}</div>
            <div>
              <div class="company-name">${esc(j.company)} ${hcTag}</div>
              <div class="role-name">${esc(j.role)}</div>
            </div>
          </div>
        </td>
        <td>
          <div class="score-wrap">
            <div class="score-num">${scoreNum}%</div>
            <div class="score-bar"><div class="score-fill" style="width:${Math.min(100, scoreNum)}%"></div></div>
          </div>
        </td>
        <td>
          <select class="status-select" data-company="${esc(j.company)}">${opts}</select>
        </td>
        <td><div class="row-actions">${inspectBtn}</div></td>
        <td>${applyBtn}</td>
      </tr>`;
    })
    .join("");
}

function renderKanban(filtered) {
  const buckets = { ready: [], applied: [], interview: [], closed: [] };
  filtered.forEach((j) => {
    const st = (j.status || "").toLowerCase();
    if (st.includes("interview") || st.includes("assessment")) buckets.interview.push(j);
    else if (st.includes("offer") || st.includes("rejected")) buckets.closed.push(j);
    else if (st.includes("applied")) buckets.applied.push(j);
    else buckets.ready.push(j);
  });

  Object.entries(buckets).forEach(([key, items]) => {
    document.getElementById(`cnt-${key}`).textContent = items.length;
    const col = document.getElementById(`col-${key}`);
    if (!items.length) {
      col.innerHTML = `<div class="empty-state" style="padding:20px 8px;">No jobs in this stage</div>`;
      return;
    }
    col.innerHTML = items
      .map((j) => {
        const hcTag = isHealthcare(j) ? `<span class="tag-hc">P1</span>` : "";
        return `<div class="k-card">
          <div class="k-card-top">
            <span class="k-title">${esc(j.company)} ${hcTag}</span>
            <span class="score-num">${esc(j.match_score || "88")}%</span>
          </div>
          <div class="k-role">${esc(j.role)}</div>
          <div class="k-actions">
            <button type="button" class="btn btn-ghost btn-sm open-drawer-btn"
              data-company="${esc(j.company)}" data-role="${esc(j.role)}"
              data-pdf="${j.pdf_exists ? esc(j.pdf_filename) : ""}"
              data-pack="${j.pack_exists ? esc(j.pack_filename) : ""}">Inspect</button>
            <a href="${esc(j.job_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">Apply</a>
          </div>
        </div>`;
      })
      .join("");
  });
}

function renderAll() {
  const filtered = getFilteredJobs();
  renderList(filtered);
  renderKanban(filtered);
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
    renderAll();
  } catch (err) {
    showToast("Failed to load jobs", "error");
  }
}

async function loadProfile() {
  try {
    const res = await fetch("/api/profile");
    if (!res.ok) return;
    const p = await res.json();
    const b = p.basics || {};
    const expHtml = (p.experience || [])
      .map(
        (e) => `<div class="profile-exp">
          <div style="font-weight:700;">${esc(e.role)} &mdash; <span style="color:var(--primary);">${esc(e.company)}</span></div>
          <div style="font-size:12px;color:var(--muted);margin:2px 0 6px;">${esc(e.duration)} &bull; ${esc(e.location)}</div>
          <ul class="prep-list">${(e.bullets || []).slice(0, 3).map((bl) => `<li>${esc(bl)}</li>`).join("")}</ul>
        </div>`
      )
      .join("");

    document.getElementById("profile-content").innerHTML = `
      <div class="profile-card">
        <h3>Candidate Source of Truth (Zero Fabrication)</h3>
        <p style="font-size:13.5px;color:var(--text-2);line-height:1.6;">
          <b>${esc(b.name)}</b> &bull; ${esc(b.location)} &bull; ${esc(b.email)} &bull; ${esc(b.phone)}<br>
          <span style="color:var(--muted);">${esc(b.domain_focus)}</span>
        </p>
      </div>
      <div class="profile-card">
        <h3>Verified Experience (~2.3 Years)</h3>
        ${expHtml}
      </div>
    `;
  } catch (err) {
    console.error(err);
  }
}

async function openDrawer(company, role, pdfFilename, packFilename) {
  document.getElementById("drawer-title").textContent = `${company} — ${role}`;
  document.getElementById("drawer-sub").textContent = pdfFilename || "Tailored Assets Inspector";

  const dlBtn = document.getElementById("drawer-download-pdf");
  const iframe = document.getElementById("pdf-iframe");
  const pdfEmpty = document.getElementById("pdf-empty");

  if (pdfFilename) {
    dlBtn.href = `/download/${encodeURIComponent(pdfFilename)}`;
    dlBtn.classList.remove("hidden");
    iframe.src = `/download/${encodeURIComponent(pdfFilename)}?inline=1`;
    iframe.classList.remove("hidden");
    pdfEmpty.classList.add("hidden");
  } else {
    dlBtn.classList.add("hidden");
    iframe.src = "about:blank";
    iframe.classList.add("hidden");
    pdfEmpty.classList.remove("hidden");
  }

  document.getElementById("drawer-dm").textContent = packFilename ? "Loading..." : "No LinkedIn DM pack generated for this older entry yet.";
  document.getElementById("drawer-cl").textContent = packFilename ? "Loading..." : "No Cover Letter generated for this older entry yet.";
  document.getElementById("drawer-study-hub").innerHTML = `<div class="empty-state">Loading Next-Level Study Guide...</div>`;
  document.getElementById("drawer-hr-emails").innerHTML = "";
  document.getElementById("drawer-hr-links").innerHTML = "";

  // Activate PDF tab by default
  switchDrawerTab("pdf");
  document.getElementById("drawer-backdrop").classList.add("open");

  if (packFilename) {
    try {
      const res = await fetch(`/api/pack/${encodeURIComponent(packFilename)}`);
      if (res.ok) {
        const data = await res.json();
        document.getElementById("drawer-dm").textContent = data.linkedin_dm || "Not available";
        document.getElementById("drawer-cl").textContent = data.cover_letter || "Not available";

        const emailsBox = document.getElementById("drawer-hr-emails");
        (data.hr_emails || []).forEach((em) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn btn-ghost btn-sm";
          btn.textContent = `Copy: ${em}`;
          btn.addEventListener("click", async () => {
            await navigator.clipboard.writeText(em);
            showToast(`Copied HR email: ${em}`, "success");
          });
          emailsBox.appendChild(btn);
        });
        if (!(data.hr_emails || []).length) {
          emailsBox.innerHTML = `<span style="font-size:12px;color:var(--muted);">No public HR email found — use LinkedIn buttons below</span>`;
        }

        const linksBox = document.getElementById("drawer-hr-links");
        const linkDefs = [
          ["Find Recruiters on LinkedIn →", data.linkedin_recruiters_url, "btn-primary"],
          ["Find Hiring Managers →", data.linkedin_hiring_mgr_url, "btn-emerald"],
          ["Google LinkedIn X-Ray →", data.google_xray_url, "btn-ghost"]
        ];
        linkDefs.forEach(([label, href, cls]) => {
          if (href) {
            const a = document.createElement("a");
            a.href = href;
            a.target = "_blank";
            a.rel = "noopener noreferrer";
            a.className = `btn ${cls} btn-sm`;
            a.textContent = label;
            linksBox.appendChild(a);
          }
        });

        const studyHub = document.getElementById("drawer-study-hub");
        const sg = data.study_guide;
        if (sg) {
          const cheatHtml = (sg.domain_cheat_sheet || []).map((c) => `<li>${esc(c)}</li>`).join("");
          const chalHtml = (sg.coding_challenges || [])
            .map(
              (ch, i) => `<div class="challenge-item">
                <div class="challenge-head">
                  <strong style="font-size:13.5px;">${i + 1}. ${esc(ch.title)}</strong>
                  <span class="lang-tag">${esc(ch.language)} &bull; ${esc(ch.key_concept)}</span>
                </div>
                <div style="font-size:12.5px;color:var(--text-2);line-height:1.5;">${esc(ch.prompt)}</div>
                <details class="reveal-box">
                  <summary>Reveal Solution Code</summary>
                  <pre class="code-block">${esc(ch.solution_code)}</pre>
                </details>
              </div>`
            )
            .join("");
          const starHtml = (sg.star_answers || [])
            .map(
              (st) => `<div class="challenge-item">
                <strong style="font-size:13px;">Q: ${esc(st.question)}</strong>
                <details class="reveal-box">
                  <summary>Reveal STAR Answer (Mapped to Your Projects)</summary>
                  <div class="star-answer">${esc(st.answer)}</div>
                </details>
              </div>`
            )
            .join("");
          const qAskHtml = (sg.questions_to_ask || []).map((q) => `<li>${esc(q)}</li>`).join("");

          studyHub.innerHTML = `
            <div class="study-card">
              <h4>1. Domain &amp; Metric Cheat-Sheet</h4>
              <ul class="prep-list">${cheatHtml}</ul>
            </div>
            <div class="study-card">
              <h4>2. Hands-On Coding Challenges (Practice &rarr; Reveal)</h4>
              ${chalHtml}
            </div>
            <div class="study-card">
              <h4>3. Behavioral &amp; Project Deep-Dives (STAR Format)</h4>
              ${starHtml}
            </div>
            <div class="study-card">
              <h4>4. System Design / Architecture Deep-Dive</h4>
              <div style="font-size:13px;font-weight:700;margin-bottom:6px;">${esc(sg.system_design_question)}</div>
              <details class="reveal-box">
                <summary>Reveal Architecture Blueprint</summary>
                <div class="star-answer">${esc(sg.system_design_blueprint)}</div>
              </details>
            </div>
            <div class="study-card">
              <h4>5. High-Signal Questions to Ask the Interviewer</h4>
              <ul class="prep-list">${qAskHtml}</ul>
            </div>
          `;
        } else {
          const pts = (data.prep_points || []).map((pt) => `<li>${esc(pt)}</li>`).join("");
          studyHub.innerHTML = `<ul class="prep-list">${pts || "<li>No study guide generated yet.</li>"}</ul>`;
        }
      }
    } catch (err) {
      document.getElementById("drawer-dm").textContent = "Could not load outreach pack.";
    }
  }
}

function switchDrawerTab(tabName) {
  document.querySelectorAll(".dtab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
  document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
}

function switchView(view) {
  activeView = view;
  const titles = {
    list: "Jobs Feed",
    kanban: "Kanban Pipeline",
    outreach: "LinkedIn Hiring Team Hub",
    profile: "My Verified Profile"
  };
  document.getElementById("view-heading").textContent = titles[view] || "Jobs Feed";

  document.querySelectorAll(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.view === view));
  document.getElementById("view-list").classList.toggle("hidden", view !== "list");
  document.getElementById("view-kanban").classList.toggle("hidden", view !== "kanban");
  document.getElementById("view-outreach").classList.toggle("hidden", view !== "outreach");
  document.getElementById("view-profile").classList.toggle("hidden", view !== "profile");
  document.getElementById("controls-bar").classList.toggle("hidden", view === "profile" || view === "outreach");
}

let outreachCards = [];

function getOutreachState() {
  try {
    return JSON.parse(localStorage.getItem("jagent_outreach_status") || "{}");
  } catch {
    return {};
  }
}

function setOutreachState(company, val) {
  const map = getOutreachState();
  map[company] = val;
  localStorage.setItem("jagent_outreach_status", JSON.stringify(map));
}

function renderOutreachGrid() {
  const grid = document.getElementById("outreach-grid");
  if (!outreachCards.length) {
    grid.innerHTML = `<div class="empty-state">No companies loaded yet. Enter any company above to generate LinkedIn Hiring Team links!</div>`;
    return;
  }
  const saved = getOutreachState();
  const states = ["Not Messaged", "Connection Sent", "DM Sent", "Replied / Call"];

  grid.innerHTML = outreachCards
    .map((c, idx) => {
      const curSt = saved[c.company] || "Not Messaged";
      const opts = states.map((s) => `<option value="${esc(s)}" ${curSt === s ? "selected" : ""}>${esc(s)}</option>`).join("");
      const hrPills = (c.hr_emails || [])
        .slice(0, 2)
        .map((em) => `<button type="button" class="btn btn-ghost btn-sm copy-text-btn" data-copy="${esc(em)}">Email: ${esc(em)}</button>`)
        .join("");

      return `<div class="outreach-card">
        <div class="outreach-card-head">
          <div class="job-cell">
            <div class="co-avatar" style="background:${avatarColor(c.company)}">${esc(initials(c.company))}</div>
            <div>
              <div class="company-name">${esc(c.company)}</div>
              <div class="role-name">${esc(c.role)}</div>
            </div>
          </div>
          <select class="outreach-status-select" data-company="${esc(c.company)}">${opts}</select>
        </div>

        <div class="outreach-links">
          <a href="${esc(c.linkedin_recruiters_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">Recruiters / HR &rarr;</a>
          <a href="${esc(c.linkedin_hiring_mgr_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-emerald btn-sm">Hiring Managers &rarr;</a>
          <a href="${esc(c.linkedin_peers_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost btn-sm">Team Referrals &rarr;</a>
          <a href="${esc(c.google_xray_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost btn-sm">Google X-Ray &rarr;</a>
        </div>

        <div class="outreach-msg-box">
          <div style="font-size:11px;font-weight:700;color:var(--primary);text-transform:uppercase;margin-bottom:4px;">300-Char Connection Note</div>
          ${esc(c.connection_note)}
        </div>

        <div class="outreach-copy-row">
          <button type="button" class="btn btn-primary btn-sm copy-text-btn" data-copy="${esc(c.connection_note)}">Copy Note</button>
          <button type="button" class="btn btn-emerald btn-sm copy-text-btn" data-copy="${esc(c.linkedin_dm)}">Copy Recruiter DM</button>
          <button type="button" class="btn btn-ghost btn-sm copy-text-btn" data-copy="${esc(c.referral_dm)}">Copy Referral DM</button>
          ${hrPills}
        </div>
      </div>`;
    })
    .join("");
}

async function loadOutreachHub() {
  try {
    const res = await fetch("/api/outreach-hub");
    if (!res.ok) return;
    const data = await res.json();
    outreachCards = data.cards || [];
    renderOutreachGrid();
  } catch (err) {
    console.error("Failed to load outreach hub:", err);
  }
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("jagent_theme", theme);
  document.getElementById("theme-toggle").textContent = theme === "dark" ? "Light Mode" : "Dark Mode";
}

document.addEventListener("DOMContentLoaded", () => {
  applyTheme(localStorage.getItem("jagent_theme") || "dark");
  loadJobs();
  loadProfile();
  loadOutreachHub();

  document.getElementById("custom-outreach-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const company = document.getElementById("custom-company").value.trim();
    const role = document.getElementById("custom-role").value.trim() || "Data Analyst / AI Automation Engineer";
    if (!company) return;
    const btn = document.getElementById("custom-outreach-btn");
    btn.disabled = true;
    btn.textContent = "Generating...";
    try {
      const res = await fetch("/api/outreach-custom", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company, role })
      });
      if (res.ok) {
        const data = await res.json();
        outreachCards = [data.card, ...outreachCards.filter((c) => c.company.toLowerCase() !== company.toLowerCase())];
        renderOutreachGrid();
        document.getElementById("custom-company").value = "";
        showToast(`LinkedIn Hiring Team targets ready for ${company}!`, "success");
      }
    } finally {
      btn.disabled = false;
      btn.textContent = "Find Hiring Team →";
    }
  });

  document.getElementById("outreach-grid").addEventListener("click", async (e) => {
    const btn = e.target.closest(".copy-text-btn");
    if (btn) {
      await navigator.clipboard.writeText(btn.dataset.copy || "");
      showToast("Copied to clipboard!", "success");
    }
  });

  document.getElementById("outreach-grid").addEventListener("change", (e) => {
    if (e.target.classList.contains("outreach-status-select")) {
      setOutreachState(e.target.dataset.company, e.target.value);
      showToast(`LinkedIn outreach marked "${e.target.value}" for ${e.target.dataset.company}`, "success");
    }
  });

  document.getElementById("theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    applyTheme(next);
  });

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("search-box").addEventListener("input", renderAll);
  document.getElementById("sort-select").addEventListener("change", (e) => {
    activeSort = e.target.value;
    renderAll();
  });

  document.querySelectorAll(".pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".pill").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      activeFilter = btn.dataset.filter;
      renderAll();
    });
  });

  document.body.addEventListener("click", (e) => {
    const btn = e.target.closest(".open-drawer-btn");
    if (btn) {
      openDrawer(btn.dataset.company, btn.dataset.role, btn.dataset.pdf, btn.dataset.pack);
    }
  });

  document.getElementById("jobs-tbody").addEventListener("change", async (e) => {
    if (e.target.classList.contains("status-select")) {
      const company = e.target.dataset.company;
      const status = e.target.value;
      await fetch("/api/status", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company, status })
      });
      const item = allJobs.find((j) => j.company === company);
      if (item) item.status = status;
      renderKanban(getFilteredJobs());
      showToast(`Saved "${status}" for ${company}`, "success");
    }
  });

  document.querySelectorAll(".dtab").forEach((b) => {
    b.addEventListener("click", () => switchDrawerTab(b.dataset.tab));
  });

  document.getElementById("drawer-close").addEventListener("click", () => {
    document.getElementById("drawer-backdrop").classList.remove("open");
  });
  document.getElementById("drawer-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "drawer-backdrop") document.getElementById("drawer-backdrop").classList.remove("open");
  });

  document.getElementById("copy-dm-btn").addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById("drawer-dm").textContent);
    showToast("LinkedIn DM copied to clipboard!", "success");
  });

  document.getElementById("copy-cl-btn").addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById("drawer-cl").textContent);
    showToast("Cover Letter copied to clipboard!", "success");
  });

  document.getElementById("discover-btn").addEventListener("click", async () => {
    const btn = document.getElementById("discover-btn");
    btn.disabled = true;
    const label = btn.querySelector("span");
    label.textContent = "Scanning ATS Boards...";
    try {
      const res = await fetch("/discover-jobs", {
        method: "POST",
        headers: { Accept: "application/json" }
      });
      if (res.ok) {
        showToast("Live job scan started! New 0–3 yr matches will appear in ~30s.", "success");
        setTimeout(loadJobs, 15000);
        setTimeout(loadJobs, 35000);
      } else {
        showToast("Could not start discovery scan.", "error");
      }
    } finally {
      setTimeout(() => {
        btn.disabled = false;
        label.textContent = "Discover Live Jobs";
      }, 4000);
    }
  });
});
