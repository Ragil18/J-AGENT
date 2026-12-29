let allJobs = [];
let allNotes = {};
let outreachCards = [];
let activeFilter = "all";
let activeSort = "newest";
let activeView = "list";
let activeDrawerKey = "";
let draggedCompany = "";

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
  setTimeout(() => el.remove(), 3400);
}

function noteKey(company, role) {
  return `${company}::${role}`;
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
    if (activeFilter === "top90") return (parseInt(j.match_score, 10) || 0) >= 90;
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
  const top90 = jobs.filter((j) => (parseInt(j.match_score, 10) || 0) >= 90).length;
  const packs = jobs.filter((j) => j.pack_exists).length;
  const scores = jobs.map((j) => parseInt(j.match_score, 10)).filter((n) => !isNaN(n));
  const avg = scores.length ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : 0;

  document.getElementById("kpi-total").textContent = total;
  document.getElementById("kpi-top").textContent = top90;
  document.getElementById("kpi-score").textContent = `${avg}%`;
  document.getElementById("kpi-packs").textContent = packs;
}

function renderList(filtered) {
  const tbody = document.getElementById("jobs-tbody");
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No matching jobs found. Paste any job URL above or click <b>Discover Live Jobs</b>.</td></tr>`;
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
      const nEntry = allNotes[noteKey(j.company, j.role)];
      const noteTag = nEntry && (nEntry.note || nEntry.followup_date)
        ? `<span class="note-dot">${nEntry.followup_date ? `Follow-up ${esc(nEntry.followup_date)}` : "Has Note"}</span>`
        : "";
      const opts = statuses
        .map((st) => `<option value="${esc(st)}" ${j.status === st ? "selected" : ""}>${esc(st)}</option>`)
        .join("");

      const inspectBtn = `<button type="button" class="btn btn-ghost btn-sm open-drawer-btn"
          data-company="${esc(j.company)}" data-role="${esc(j.role)}"
          data-pdf="${j.pdf_exists ? esc(j.pdf_filename) : ""}"
          data-pack="${j.pack_exists ? esc(j.pack_filename) : ""}">
          ${j.pack_exists ? "PDF &amp; Study Hub" : "Preview PDF"}
        </button>`;

      const applyBtn = (j.job_url || "").startsWith("http")
        ? `<a href="${esc(j.job_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">Apply &rarr;</a>`
        : `<span style="color:var(--muted);font-size:12px;">—</span>`;

      return `<tr>
        <td>
          <div class="job-cell">
            <div class="co-avatar" style="background:${avatarColor(j.company)}">${esc(initials(j.company))}</div>
            <div>
              <div class="company-name">${esc(j.company)} ${noteTag}</div>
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
      col.innerHTML = `<div class="empty-state" style="padding:20px 8px;">Drop card here</div>`;
      return;
    }
    col.innerHTML = items
      .map((j) => {
        return `<div class="k-card" draggable="true" data-company="${esc(j.company)}">
          <div class="k-card-top">
            <span class="k-title">${esc(j.company)}</span>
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

async function persistStatus(company, status) {
  await fetch("/api/status", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company, status })
  });
  allJobs.forEach((j) => {
    if (j.company === company) j.status = status;
  });
  renderAll();
  loadAnalytics();
  showToast(`Moved ${company} → "${status}"`, "success");
}

async function loadJobs() {
  try {
    const [jobsRes, notesRes] = await Promise.all([fetch("/api/jobs"), fetch("/api/notes")]);
    if (jobsRes.status === 401) {
      window.location.href = "/login";
      return;
    }
    const jData = await jobsRes.json();
    const nData = notesRes.ok ? await notesRes.json() : { notes: {} };
    allJobs = jData.jobs || [];
    allNotes = nData.notes || {};
    updateKPIs(allJobs);
    renderAll();
  } catch (err) {
    showToast("Failed to load jobs", "error");
  }
}

/* ================= Analytics Charts ================= */
function renderBarGroup(containerId, items, total, color) {
  const el = document.getElementById(containerId);
  const denom = Math.max(total, 1);
  el.innerHTML = items
    .map(([label, val]) => {
      const pct = Math.round((val / denom) * 100);
      return `<div class="bar-row">
        <div class="bar-meta"><span>${esc(label)}</span><span>${val} (${pct}%)</span></div>
        <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${color};"></div></div>
      </div>`;
    })
    .join("");
}

async function loadAnalytics() {
  try {
    const res = await fetch("/api/analytics");
    if (!res.ok) return;
    const d = await res.json();
    renderBarGroup(
      "chart-funnel",
      [
        ["Ready to Apply", d.funnel.ready],
        ["Applied", d.funnel.applied],
        ["Interview / Task", d.funnel.interview],
        ["Offer", d.funnel.offer],
        ["Rejected", d.funnel.rejected]
      ],
      d.total,
      "linear-gradient(90deg,#3b82f6,#10b981)"
    );
    renderBarGroup(
      "chart-tracks",
      Object.entries(d.tracks || {}),
      d.total,
      "linear-gradient(90deg,#8b5cf6,#3b82f6)"
    );
    renderBarGroup(
      "chart-scores",
      [
        ["90%+ Elite Match", d.scores["90+"]],
        ["80–89% Strong Match", d.scores["80-89"]],
        ["< 80% Baseline", d.scores["<80"]]
      ],
      d.total,
      "linear-gradient(90deg,#10b981,#06b6d4)"
    );
  } catch (err) {
    console.error(err);
  }
}

/* ================= Profile View (Editable Basics) ================= */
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
        <h3>Editable Contact &amp; Preferences (Saves to master_profile.json)</h3>
        <form id="profile-edit-form" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin-top:10px;">
          <div><label style="font-size:11.5px;color:var(--muted);display:block;margin-bottom:4px;">Email</label><input name="email" class="search-input" style="width:100%;" value="${esc(b.email)}"></div>
          <div><label style="font-size:11.5px;color:var(--muted);display:block;margin-bottom:4px;">Phone</label><input name="phone" class="search-input" style="width:100%;" value="${esc(b.phone)}"></div>
          <div><label style="font-size:11.5px;color:var(--muted);display:block;margin-bottom:4px;">Notice Period</label><input name="notice_period" class="search-input" style="width:100%;" value="${esc(b.notice_period)}"></div>
          <div><label style="font-size:11.5px;color:var(--muted);display:block;margin-bottom:4px;">Expected CTC</label><input name="expected_ctc" class="search-input" style="width:100%;" value="${esc(b.expected_ctc)}"></div>
          <div><label style="font-size:11.5px;color:var(--muted);display:block;margin-bottom:4px;">Portfolio URL</label><input name="portfolio" class="search-input" style="width:100%;" value="${esc(b.portfolio)}"></div>
          <div style="display:flex;align-items:flex-end;"><button type="submit" class="btn btn-emerald" style="width:100%;justify-content:center;">Save Profile Changes</button></div>
        </form>
      </div>
      <div class="profile-card">
        <h3>Verified Experience (~2.4 Years &bull; Locked Against Fabrication)</h3>
        ${expHtml}
      </div>
    `;

    document.getElementById("profile-edit-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = Object.fromEntries(fd.entries());
      const r = await fetch("/api/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      });
      if (r.ok) showToast("Profile updated in master_profile.json!", "success");
    });
  } catch (err) {
    console.error(err);
  }
}

/* ================= Study Checklist Persistence ================= */
function getStudyChecks(key) {
  try {
    return JSON.parse(localStorage.getItem(`jagent_study_${key}`) || "{}");
  } catch {
    return {};
  }
}

function toggleStudyCheck(key, itemId, checked) {
  const map = getStudyChecks(key);
  map[itemId] = checked;
  localStorage.setItem(`jagent_study_${key}`, JSON.stringify(map));
  updateStudyProgressBar(key);
}

function updateStudyProgressBar(key) {
  const boxes = document.querySelectorAll("#drawer-study-hub .study-chk");
  if (!boxes.length) return;
  const done = Array.from(boxes).filter((b) => b.checked).length;
  const pct = Math.round((done / boxes.length) * 100);
  const label = document.getElementById("study-prog-label");
  const fill = document.getElementById("study-prog-fill");
  if (label) label.textContent = `${done}/${boxes.length} Mastered (${pct}%)`;
  if (fill) fill.style.width = `${pct}%`;
}

/* ================= Slide-Over Drawer ================= */
async function openDrawer(company, role, pdfFilename, packFilename) {
  activeDrawerKey = noteKey(company, role);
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

  // Load saved Note & Follow-Up Date
  const savedNote = allNotes[activeDrawerKey] || {};
  document.getElementById("note-date").value = savedNote.followup_date || "";
  document.getElementById("note-text").value = savedNote.note || "";

  document.getElementById("drawer-dm").textContent = packFilename ? "Loading..." : "No LinkedIn DM pack yet.";
  document.getElementById("drawer-cl").textContent = packFilename ? "Loading..." : "No Cover Letter yet.";
  document.getElementById("drawer-study-hub").innerHTML = `<div class="empty-state">Loading Next-Level Study Guide...</div>`;
  document.getElementById("drawer-hr-emails").innerHTML = "";
  document.getElementById("drawer-hr-links").innerHTML = "";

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

        const linksBox = document.getElementById("drawer-hr-links");
        [
          ["Find Recruiters on LinkedIn →", data.linkedin_recruiters_url, "btn-primary"],
          ["Find Hiring Managers →", data.linkedin_hiring_mgr_url, "btn-emerald"],
          ["Google X-Ray →", data.google_xray_url, "btn-ghost"]
        ].forEach(([label, href, cls]) => {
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
        const checks = getStudyChecks(activeDrawerKey);
        if (sg) {
          const cheatHtml = (sg.domain_cheat_sheet || []).map((c) => `<li>${esc(c)}</li>`).join("");
          const chalHtml = (sg.coding_challenges || [])
            .map((ch, i) => {
              const cid = `chal_${i}`;
              return `<div class="challenge-item">
                <div class="challenge-head">
                  <strong style="font-size:13.5px;">${i + 1}. ${esc(ch.title)}</strong>
                  <span class="lang-tag">${esc(ch.language)} &bull; ${esc(ch.key_concept)}</span>
                </div>
                <div style="font-size:12.5px;color:var(--text-2);line-height:1.5;">${esc(ch.prompt)}</div>
                <label class="check-label"><input type="checkbox" class="study-chk" data-cid="${cid}" ${checks[cid] ? "checked" : ""}><span>Mark challenge mastered</span></label>
                <details class="reveal-box">
                  <summary>Reveal Solution Code</summary>
                  <pre class="code-block">${esc(ch.solution_code)}</pre>
                </details>
              </div>`;
            })
            .join("");

          const starHtml = (sg.star_answers || [])
            .map((st, i) => {
              const cid = `star_${i}`;
              return `<div class="challenge-item">
                <strong style="font-size:13px;">Q: ${esc(st.question)}</strong><br>
                <label class="check-label"><input type="checkbox" class="study-chk" data-cid="${cid}" ${checks[cid] ? "checked" : ""}><span>Rehearsed out loud</span></label>
                <details class="reveal-box">
                  <summary>Reveal STAR Answer</summary>
                  <div class="star-answer">${esc(st.answer)}</div>
                </details>
              </div>`;
            })
            .join("");

          const qAskHtml = (sg.questions_to_ask || []).map((q) => `<li>${esc(q)}</li>`).join("");

          studyHub.innerHTML = `
            <div class="study-progress-wrap">
              <div class="bar-meta" style="margin-bottom:6px;"><span>Interview Readiness Progress</span><span id="study-prog-label">0%</span></div>
              <div class="bar-track"><div id="study-prog-fill" class="bar-fill" style="width:0%;background:linear-gradient(90deg,#10b981,#3b82f6);"></div></div>
            </div>
            <div class="study-card"><h4>1. Domain &amp; Metric Cheat-Sheet</h4><ul class="prep-list">${cheatHtml}</ul></div>
            <div class="study-card"><h4>2. Hands-On Coding Challenges</h4>${chalHtml}</div>
            <div class="study-card"><h4>3. Behavioral &amp; Project Deep-Dives (STAR)</h4>${starHtml}</div>
            <div class="study-card">
              <h4>4. System Design Blueprint</h4>
              <div style="font-size:13px;font-weight:700;margin-bottom:6px;">${esc(sg.system_design_question)}</div>
              <details class="reveal-box"><summary>Reveal Architecture Blueprint</summary><div class="star-answer">${esc(sg.system_design_blueprint)}</div></details>
            </div>
            <div class="study-card"><h4>5. Questions to Ask the Interviewer</h4><ul class="prep-list">${qAskHtml}</ul></div>
          `;
          updateStudyProgressBar(activeDrawerKey);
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
    kanban: "Drag-and-Drop Kanban",
    outreach: "LinkedIn Hiring Team Hub",
    analytics: "Analytics & Funnel",
    profile: "My Verified Profile"
  };
  document.getElementById("view-heading").textContent = titles[view] || "Jobs Feed";

  document.querySelectorAll(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.view === view));
  ["list", "kanban", "outreach", "analytics", "profile"].forEach((v) => {
    document.getElementById(`view-${v}`).classList.toggle("hidden", view !== v);
  });
  document.getElementById("controls-bar").classList.toggle("hidden", view !== "list" && view !== "kanban");
  if (view === "analytics") loadAnalytics();
}

/* ================= LinkedIn Outreach Hub ================= */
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
    grid.innerHTML = `<div class="empty-state">Enter any company above to generate LinkedIn Hiring Team links!</div>`;
    return;
  }
  const saved = getOutreachState();
  const states = ["Not Messaged", "Connection Sent", "DM Sent", "Replied / Call"];

  grid.innerHTML = outreachCards
    .map((c) => {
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
    console.error(err);
  }
}

/* ================= Ctrl+K Command Palette ================= */
function openCmdPalette() {
  document.getElementById("cmd-backdrop").classList.add("open");
  const inp = document.getElementById("cmd-input");
  inp.value = "";
  renderCmdResults("");
  inp.focus();
}

function closeCmdPalette() {
  document.getElementById("cmd-backdrop").classList.remove("open");
}

function renderCmdResults(q) {
  const ql = (q || "").trim().toLowerCase();
  const actions = [
    { label: "View: Jobs Feed", hint: "Navigation", run: () => switchView("list") },
    { label: "View: Drag-and-Drop Kanban", hint: "Navigation", run: () => switchView("kanban") },
    { label: "View: LinkedIn Hiring Team Hub", hint: "Outreach", run: () => switchView("outreach") },
    { label: "View: Analytics & Funnel", hint: "Charts", run: () => switchView("analytics") },
    { label: "View: My Verified Profile", hint: "Settings", run: () => switchView("profile") },
    { label: "Action: Toggle Dark / Light Mode", hint: "Theme", run: () => document.getElementById("theme-toggle").click() },
    { label: "Action: Discover Live Jobs Now", hint: "Scout", run: () => document.getElementById("discover-btn").click() }
  ];

  allJobs.forEach((j) => {
    actions.push({
      label: `Inspect: ${j.company} — ${j.role}`,
      hint: `${j.match_score || 88}% ATS`,
      run: () => openDrawer(j.company, j.role, j.pdf_exists ? j.pdf_filename : "", j.pack_exists ? j.pack_filename : "")
    });
  });

  const matched = actions.filter((a) => !ql || a.label.toLowerCase().includes(ql) || a.hint.toLowerCase().includes(ql)).slice(0, 10);
  const box = document.getElementById("cmd-results");
  box.innerHTML = "";
  matched.forEach((item) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cmd-item";
    btn.innerHTML = `<span>${esc(item.label)}</span><span class="cmd-hint">${esc(item.hint)}</span>`;
    btn.addEventListener("click", () => {
      closeCmdPalette();
      item.run();
    });
    box.appendChild(btn);
  });
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("jagent_theme", theme);
  document.getElementById("theme-toggle").textContent = theme === "dark" ? "Light Mode" : "Dark Mode";
}

/* ================= Bootstrap ================= */
document.addEventListener("DOMContentLoaded", () => {
  applyTheme(localStorage.getItem("jagent_theme") || "dark");
  loadJobs();
  loadProfile();
  loadOutreachHub();
  loadAnalytics();

  document.getElementById("theme-toggle").addEventListener("click", () => {
    applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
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

  // Quick-Tailor Any Job URL or Pasted JD Text
  document.getElementById("quick-tailor-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const urlInput = document.getElementById("qt-url");
    const btn = document.getElementById("qt-btn");
    const statusBox = document.getElementById("qt-status");
    let rawInput = urlInput.value.trim();
    if (!rawInput) return;

    // Auto-add https:// if user pasted a domain without protocol (e.g. freshworks.com/jobs/...)
    const looksLikeBareUrl = !rawInput.includes(" ") && rawInput.includes(".") && !/^https?:\/\//i.test(rawInput);
    if (looksLikeBareUrl) {
      rawInput = "https://" + rawInput;
    }
    const isUrl = /^https?:\/\//i.test(rawInput);

    btn.disabled = true;
    btn.textContent = "Tailoring...";
    statusBox.classList.remove("hidden");
    statusBox.style.borderColor = "var(--accent)";
    statusBox.style.color = "var(--text)";
    statusBox.textContent = isUrl
      ? "⏳ Scraping live job page & building your tailored 1-Page ATS PDF + Study Pack (~10–15s — please wait, do not refresh)..."
      : "⏳ Analyzing pasted Job Description & building your tailored 1-Page ATS PDF + Study Pack (~5s)...";
    showToast("Generating tailored 1-Page PDF + Study Pack...", "info");

    try {
      const res = await fetch("/api/tailor-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(isUrl ? { job_url: rawInput } : { job_url: "", raw_jd_text: rawInput })
      });
      if (res.ok) {
        const data = await res.json();
        urlInput.value = "";
        statusBox.style.borderColor = "#10b981";
        statusBox.innerHTML = `✅ Ready! <strong>${esc(data.company)} — ${esc(data.role)}</strong> (${esc(data.match_score)}% ATS Match) &bull; Opening 1-Page PDF &amp; Study Hub...`;
        await loadJobs();
        loadOutreachHub();
        loadAnalytics();
        showToast(`Ready! ${data.company} (${data.match_score}% Match)`, "success");
        openDrawer(data.company, data.role, data.pdf_filename, data.pack_filename);
      } else {
        const err = await res.json().catch(() => ({}));
        const msg = err.detail || `Server returned HTTP ${res.status}`;
        statusBox.style.borderColor = "#ef4444";
        statusBox.textContent = `❌ Could not tailor: ${msg}`;
        showToast(msg, "error");
      }
    } catch (netErr) {
      statusBox.style.borderColor = "#ef4444";
      statusBox.textContent = `❌ Network error while tailoring: ${netErr.message}. Check that the local server is running.`;
      showToast("Network error while tailoring.", "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Tailor Now →";
    }
  });

  // Drag-and-Drop Kanban Listeners
  document.getElementById("view-kanban").addEventListener("dragstart", (e) => {
    const card = e.target.closest(".k-card");
    if (!card) return;
    draggedCompany = card.dataset.company;
    card.classList.add("dragging");
  });
  document.getElementById("view-kanban").addEventListener("dragend", (e) => {
    const card = e.target.closest(".k-card");
    if (card) card.classList.remove("dragging");
    document.querySelectorAll(".kanban-col").forEach((c) => c.classList.remove("drag-over"));
  });
  document.querySelectorAll(".kanban-col").forEach((col) => {
    col.addEventListener("dragover", (e) => {
      e.preventDefault();
      col.classList.add("drag-over");
    });
    col.addEventListener("dragleave", () => col.classList.remove("drag-over"));
    col.addEventListener("drop", async (e) => {
      e.preventDefault();
      col.classList.remove("drag-over");
      const newStatus = col.dataset.dropStatus;
      if (draggedCompany && newStatus) {
        const comp = draggedCompany;
        draggedCompany = "";
        await persistStatus(comp, newStatus);
      }
    });
  });

  // Global delegation for drawer buttons, study checkboxes, copy buttons
  document.body.addEventListener("click", (e) => {
    const btn = e.target.closest(".open-drawer-btn");
    if (btn) openDrawer(btn.dataset.company, btn.dataset.role, btn.dataset.pdf, btn.dataset.pack);
  });

  document.getElementById("drawer-study-hub").addEventListener("change", (e) => {
    if (e.target.classList.contains("study-chk")) {
      toggleStudyCheck(activeDrawerKey, e.target.dataset.cid, e.target.checked);
    }
  });

  document.getElementById("jobs-tbody").addEventListener("change", async (e) => {
    if (e.target.classList.contains("status-select")) {
      await persistStatus(e.target.dataset.company, e.target.value);
    }
  });

  document.getElementById("note-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!activeDrawerKey) return;
    const note = document.getElementById("note-text").value;
    const followup_date = document.getElementById("note-date").value;
    const res = await fetch("/api/notes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: activeDrawerKey, note, followup_date })
    });
    if (res.ok) {
      allNotes[activeDrawerKey] = { note, followup_date };
      renderAll();
      showToast("Note & follow-up reminder saved!", "success");
    }
  });

  document.querySelectorAll(".dtab").forEach((b) => b.addEventListener("click", () => switchDrawerTab(b.dataset.tab)));
  document.getElementById("drawer-close").addEventListener("click", () => document.getElementById("drawer-backdrop").classList.remove("open"));
  document.getElementById("drawer-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "drawer-backdrop") document.getElementById("drawer-backdrop").classList.remove("open");
  });

  document.getElementById("copy-dm-btn").addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById("drawer-dm").textContent);
    showToast("LinkedIn DM copied!", "success");
  });
  document.getElementById("copy-cl-btn").addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById("drawer-cl").textContent);
    showToast("Cover Letter copied!", "success");
  });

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
      showToast(`LinkedIn outreach marked "${e.target.value}"`, "success");
    }
  });

  // Command Palette & Keyboard Shortcuts (Ctrl+K, Esc, /)
  document.getElementById("cmd-trigger").addEventListener("click", openCmdPalette);
  document.getElementById("cmd-input").addEventListener("input", (e) => renderCmdResults(e.target.value));
  document.getElementById("cmd-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "cmd-backdrop") closeCmdPalette();
  });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCmdPalette();
    } else if (e.key === "Escape") {
      closeCmdPalette();
      document.getElementById("drawer-backdrop").classList.remove("open");
    } else if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) {
      e.preventDefault();
      document.getElementById("search-box")?.focus();
    }
  });

  document.getElementById("discover-btn").addEventListener("click", async () => {
    const btn = document.getElementById("discover-btn");
    btn.disabled = true;
    const label = btn.querySelector("span");
    label.textContent = "Scanning ATS Boards...";
    try {
      const res = await fetch("/discover-jobs", { method: "POST", headers: { Accept: "application/json" } });
      if (res.ok) {
        showToast("Live job scan started! New 0–3 yr matches will appear in ~30s.", "success");
        setTimeout(() => { loadJobs(); loadAnalytics(); loadOutreachHub(); }, 18000);
      }
    } finally {
      setTimeout(() => {
        btn.disabled = false;
        label.textContent = "Discover Live Jobs";
      }, 4000);
    }
  });
});
