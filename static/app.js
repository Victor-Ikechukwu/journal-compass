/* Journal Compass front-end (no build step). */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

let META = null;
const DEFAULTS = () => ({
  q: "", fields: new Set(), quartiles: new Set(["Q1", "Q2"]), indexes: new Set(), models: new Set(),
  free: true, oa: false, diamond: false, wos: false, types: "journal", minMetric: "citable_3y", minValue: 0,
  maxPub: "", maxReview: "",
  sort: "score", order: "desc", offset: 0,
});
const state = Object.assign(DEFAULTS(), { view: store.get("view", "cards") });
if (state.view === "table") state.sort = "sjr";
const pageSize = () => (state.view === "table" ? 50 : 30);
const fmtN = (v, d = 0) => (v == null ? "–" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
// SCImago-style table columns: [key, label, format, sortable]
const COLS = () => {
  const y = META?.sources?.sjr_import?.year || "year";
  return [
    ["rank", "", null, false],
    ["title", "Title", null, true],
    ["type", "Type", null, false],
    ["sjr", "SJR", null, true],
    ["citescore", "CiteScore", (v) => fmtN(v, 1), true],
    ["jif", "Impact Factor (JIF)", (v) => fmtN(v, 1), true],
    ["model", "Publishing model", null, false],
    ["review_days", "Review (days)", (v) => fmtN(v), true],
    ["pub_days", "Accept → Online (days)", (v) => fmtN(v), true],
    ["links", "Links", null, false],
    ["h_index", "H index", (v) => fmtN(v), true],
    ["docs_year", `Total Docs. (${y})`, (v) => fmtN(v), true],
    ["docs_3y", "Total Docs. (3years)", (v) => fmtN(v), true],
    ["refs", `Total Refs. (${y})`, (v) => fmtN(v), true],
    ["cites_3y", "Total Citations (3years)", (v) => fmtN(v), true],
    ["citable_3y", "Citable Docs. (3years)", (v) => fmtN(v), true],
    ["cites_per_doc", "Citations / Doc. (2years)", (v) => fmtN(v, 2), true],
    ["refs_per_doc", `Ref. / Doc. (${y})`, (v) => fmtN(v, 2), true],
    ["female_pct", `%Female (${y})`, (v) => fmtN(v, 2), true],
    ["cc", "", null, false],
  ];
};

/* ---------------- theme: system -> light -> dark ---------------- */
const THEMES = { system: "System", light: "Light", dark: "Dark" };
function currentTheme() { try { const t = localStorage.getItem("theme"); return t in THEMES ? t : "system"; } catch { return "system"; } }
function applyTheme(mode) {
  const root = document.documentElement;
  if (mode === "system") root.removeAttribute("data-theme"); else root.setAttribute("data-theme", mode);
  try { mode === "system" ? localStorage.removeItem("theme") : localStorage.setItem("theme", mode); } catch {}
  const btn = $("#themeBtn");
  btn.dataset.mode = mode;
  $(".tlabel", btn).textContent = THEMES[mode];
  btn.setAttribute("aria-label", `Theme: ${THEMES[mode]}${mode === "system" ? " (follows your device)" : ""}. Click to change.`);
  btn.title = btn.getAttribute("aria-label");
  const dark = mode === "dark" || (mode === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  $('meta[name="theme-color"]').setAttribute("content", dark ? "#0f1513" : "#0f4c5c");
}
$("#themeBtn").addEventListener("click", () => {
  const order = ["system", "light", "dark"];
  applyTheme(order[(order.indexOf(currentTheme()) + 1) % order.length]);
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (currentTheme() === "system") applyTheme("system"); });
applyTheme(currentTheme());

/* ---------------- tabs ---------------- */
function showTab(name) {
  $$(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  store.set("tab", name);
  if (name === "advisor") $("#chatInput").focus({ preventScroll: true });
}
$$(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-goto]"); if (!a) return;
  e.preventDefault(); showTab(a.dataset.goto); requestAnimationFrame(() => window.scrollTo(0, 0));
});
if (location.hash === "#about") store.set("tab", "about");

/* ---------------- card rendering ---------------- */
function issnText(j) {
  const both = [j.issn, j.eissn].filter((x, i, a) => x && a.indexOf(x) === i);
  if (!both.length) return "";
  if (j.issn_unordered) return `ISSN/eISSN ${both.join(", ")}`;
  return [j.issn && `ISSN ${j.issn}`, j.eissn && j.eissn !== j.issn && `eISSN ${j.eissn}`].filter(Boolean).join(" · ");
}
function badgeHTML(j) {
  const out = [];
  if (j.quartile) out.push(`<span class="b ${j.quartile.toLowerCase()}" title="Quartile source: ${esc(j.quartile_source)}">${esc(j.quartile)}</span>`);
  for (const i of j.indexes) {
    const wd = i !== "Scopus" && j.wos_source === "Wikidata";
    out.push(`<span class="b ${i === "Scopus" ? "" : "wos"}${wd ? " wd" : ""}" title="${i === "Scopus" ? "Scopus (SCImago)" : `Web of Science ${esc(i)} — source: ${esc(j.wos_source || "")}${wd ? " (community data, confirm on the WoS link)" : ""}`}">${esc(i)}${wd ? "*" : ""}</span>`);
  }
  out.push(`<span class="b ${j.free_route ? "free" : "paid"}" title="${esc(j.model_desc)}">${esc(j.model_label)}</span>`);
  if (j.sjr != null) out.push(`<span class="b" title="SCImago Journal Rank">SJR ${fmtN(j.sjr, 3)}</span>`);
  if (j.citescore != null) out.push(`<span class="b" title="Scopus CiteScore ${esc(j.citescore_year || "")}">CiteScore ${fmtN(j.citescore, 1)}</span>`);
  if (j.jif != null) out.push(`<span class="b wos" title="Journal Impact Factor ${esc(j.jif_year || "")}">JIF ${fmtN(j.jif, 1)}${j.jif_q ? " " + esc(j.jif_q) : ""}</span>`);
  if (j.h_index) out.push(`<span class="b" title="H index">h ${j.h_index}</span>`);
  if (j.review_days != null || j.pub_days != null) {
    const bits = [j.review_days != null && `review ~${j.review_days} d`, j.pub_days != null && `online ~${j.pub_days} d after acceptance`].filter(Boolean);
    out.push(`<span class="b speed" title="Median over ${esc(j.speed_n)} recent articles (${esc(j.speed_source)})">⏱ ${esc(bits.join(" · "))}</span>`);
  }
  if (j.discontinued) out.push(`<span class="b paid" title="${esc(j.discontinued)}">Discontinued by Scopus</span>`);
  return out.join("");
}

function card(j, rank, extra = "") {
  const node = $("#cardTpl").content.firstElementChild.cloneNode(true);
  $("h3", node).innerHTML = `${rank ? `<span class="rank">#${rank}</span>` : ""}${esc(j.title)}`;
  $(".pub", node).textContent = [j.publisher, issnText(j)].filter(Boolean).join(" · ");
  const score = j.match_score ?? j.score;
  $(".ring .fg", node).style.strokeDasharray = `${score} 100`;
  $(".ring b", node).textContent = score;
  $(".ring", node).title = j.match_score != null ? `Match score (fit ${j.fit}%)` : "Publish Score: quartile + indexing + free route + field impact";
  $(".badges", node).innerHTML = badgeHTML(j);
  $(".fieldsline", node).textContent = j.field_labels.join(" · ");
  $(".note", node).textContent = j.note || "";
  if (extra) $(".fieldsline", node).insertAdjacentHTML("afterend", extra);
  const L = j.links;
  $(".links", node).innerHTML = [
    L.homepage && `<a href="${esc(L.homepage)}" target="_blank" rel="noopener">Journal site</a>`,
    `<a href="${esc(L.wos)}" target="_blank" rel="noopener">Web of Science</a>`,
    `<a href="${esc(L.scopus)}" target="_blank" rel="noopener">Scopus</a>`,
    `<a href="${esc(j.sjr_link || L.sjr)}" target="_blank" rel="noopener">SJR</a>`,
    `<a href="${esc(L.doaj)}" target="_blank" rel="noopener">DOAJ</a>`,
    `<a href="#" data-ask="${esc(j.title)}">Ask advisor</a>`,
  ].filter(Boolean).join("");
  $("[data-ask]", node).addEventListener("click", (e) => {
    e.preventDefault();
    showTab("advisor");
    sendChat(`Tell me about "${j.title}" (ISSN ${j.issn}): scope, how to publish there without paying an APC, and similar alternatives.`);
  });
  return node;
}

/* ---------------- explore ---------------- */
async function loadMeta() {
  META = await (await fetch("/api/meta")).json();
  const s = META.stats;
  const freeOA = (s.by_model.diamond || 0) + (s.by_model.s2o || 0) + (s.by_model.scoap3 || 0);
  $("#stats").innerHTML = [
    [s.total, "Scopus sources"], [s.q12, "Q1/Q2 journals"], [s.q12_free, "Q1/Q2 with a no-APC route"],
    [s.diamond || freeOA, "diamond open access"], ...(s.timed ? [[s.timed, "with review-time data"]] : []),
    [Object.keys(META.fields).length, "fields"],
  ].map(([n, l]) => `<div class="stat"><b>${fmtN(n)}</b><span>${l}</span></div>`).join("");
  const fc = $("#fieldChips");
  fc.innerHTML = `<button class="chip on" data-f="">All fields</button>` + Object.entries(META.fields)
    .map(([k, v]) => `<button class="chip" data-f="${k}">${esc(v)}<small>${s.by_field[k] || 0}</small></button>`).join("");
  fc.addEventListener("click", (e) => {
    const b = e.target.closest(".chip"); if (!b) return;
    const f = b.dataset.f;
    if (!f) state.fields.clear(); else state.fields.has(f) ? state.fields.delete(f) : state.fields.add(f);
    syncFieldChips(); runSearch(true);
  });
  const mf = $("#matchField");
  mf.insertAdjacentHTML("beforeend", Object.entries(META.fields).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join(""));
  const pill = $("#aiMode");
  pill.textContent = META.ai_enabled ? `${META.provider === "gemini" ? "Gemini" : "Claude"} · ${META.model}` : "Offline mode";
  pill.classList.toggle("on", META.ai_enabled);
  const src = META.sources;
  $("#srcInfo").textContent = (src.seed_generated ? ` (verified ${src.seed_generated})` : "") + (src.sjr_import ? ` + SCImago SJR ${src.sjr_import.year} (${src.sjr_import.count} journals)` : "");
}
function syncFieldChips() {
  $$("#fieldChips .chip").forEach((c) => c.classList.toggle("on", c.dataset.f ? state.fields.has(c.dataset.f) : state.fields.size === 0));
}

$$(".filters .seg").forEach((seg) => seg.addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const set = state[seg.dataset.filter];
  set.has(b.dataset.v) ? set.delete(b.dataset.v) : set.add(b.dataset.v);
  b.classList.toggle("on"); runSearch(true);
}));
const toggleMap = { freeOnly: "free", oaOnly: "oa", diamondOnly: "diamond", wosOnly: "wos" };
for (const [id, key] of Object.entries(toggleMap)) $(`#${id}`).addEventListener("change", (e) => { state[key] = e.target.checked; runSearch(true); });
$("#types").addEventListener("change", (e) => { state.types = e.target.value; runSearch(true); });
$("#applyMin").addEventListener("click", () => { state.minValue = Number($("#minValue").value) || 0; state.minMetric = $("#minMetric").value; runSearch(true); });
$("#minValue").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#applyMin").click(); });
const ASC_FIRST = new Set(["title", "review_days", "pub_days", "total_days"]);
$("#maxPub").addEventListener("change", (e) => { state.maxPub = e.target.value; runSearch(true); });
$("#maxReview").addEventListener("change", (e) => { state.maxReview = e.target.value; runSearch(true); });
$("#fastPreset").addEventListener("click", () => {
  state.maxPub = "30"; $("#maxPub").value = "30";
  state.maxReview = "120"; $("#maxReview").value = "120";
  setSort("total_days");
});
function setSort(key, order) {
  state.sort = key; state.order = order || (ASC_FIRST.has(key) ? "asc" : "desc");
  const opt = [...$("#sort").options].find((o) => o.value === key);
  if (opt) $("#sort").value = key;
  runSearch(true);
}
$("#sort").addEventListener("change", (e) => setSort(e.target.value));
let qTimer;
$("#q").addEventListener("input", (e) => { clearTimeout(qTimer); qTimer = setTimeout(() => { state.q = e.target.value.trim(); runSearch(true); }, 250); });
$("#more").addEventListener("click", () => { state.offset += pageSize(); runSearch(false); });
$("#viewSeg").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  state.view = b.dataset.view; store.set("view", state.view);
  if (state.view === "table" && state.sort === "score") { state.sort = "sjr"; $("#sort").value = "sjr"; }
  syncView(); runSearch(true);
});
function syncView() {
  $$("#viewSeg button").forEach((b) => b.classList.toggle("on", b.dataset.view === state.view));
  $("#results").hidden = state.view === "table";
  $("#tableWrap").hidden = state.view !== "table";
}
$("#resetFilters").addEventListener("click", () => {
  Object.assign(state, DEFAULTS());
  if (state.view === "table") state.sort = "sjr";
  $("#q").value = ""; $("#sort").value = state.sort; $("#types").value = "journal"; $("#minValue").value = 0; $("#minMetric").value = "citable_3y";
  $("#maxPub").value = ""; $("#maxReview").value = "";
  for (const [id, key] of Object.entries(toggleMap)) $(`#${id}`).checked = state[key];
  $$(".filters .seg button").forEach((b) => b.classList.toggle("on", b.parentElement.dataset.filter === "quartiles" && state.quartiles.has(b.dataset.v)));
  syncFieldChips(); runSearch(true);
});

function renderTableHead() {
  $("#jtable thead tr").innerHTML = COLS().map(([k, label, , sortable]) => {
    const active = state.sort === k;
    const arr = active ? `<span class="arr">${state.order === "asc" ? "↑" : "↓"}</span>` : "";
    const cls = [sortable ? "" : "nosort", ["title", "type", "model"].includes(k) ? "left" : "", k === "title" ? "title" : ""].join(" ");
    return `<th class="${cls}" ${sortable ? `data-sort="${k}"` : ""}>${arr}${esc(label)}</th>`;
  }).join("");
}
$("#jtable thead").addEventListener("click", (e) => {
  const th = e.target.closest("th[data-sort]"); if (!th) return;
  const k = th.dataset.sort;
  setSort(k, state.sort === k ? (state.order === "asc" ? "desc" : "asc") : (ASC_FIRST.has(k) ? "asc" : "desc"));
});
function tableRow(j, n) {
  const cells = COLS().map(([k, , fmt]) => {
    if (k === "rank") return `<td class="rk">${n}</td>`;
    if (k === "title") {
      const href = j.sjr_link || j.links.sjr;
      const ids = issnText(j);
      const wos = j.indexes.filter((x) => x !== "Scopus").join("/");
      const wosTxt = wos ? ` · <span title="Web of Science — source: ${esc(j.wos_source || "")}">${esc(wos)}${j.wos_source === "Wikidata" ? "*" : ""}</span>` : "";
      return `<td class="title left"><a href="${esc(href)}" target="_blank" rel="noopener">${esc(j.title)} ↗</a><small>${esc(j.publisher || "")}${wosTxt}</small><small class="ids">${esc(ids)}</small></td>`;
    }
    if (k === "links") return `<td class="left linkcell"><a class="lk wos" href="${esc(j.links.wos)}" target="_blank" rel="noopener" title="Web of Science Master Journal List">WoS</a><a class="lk scopus" href="${esc(j.links.scopus)}" target="_blank" rel="noopener" title="Scopus source page">Scopus</a></td>`;
    if ((k === "review_days" || k === "pub_days") && j[k] != null) {
      const fast = (k === "pub_days" && j[k] <= 14) || (k === "review_days" && j[k] <= 60);
      return `<td class="${fast ? "fast" : ""}" title="Median over ${esc(j.speed_n)} recent articles (${esc(j.speed_source)}, ${esc(j.speed_as_of)})">${fmtN(j[k])}</td>`;
    }
    if (k === "jif" && j.jif != null) return `<td title="JIF ${esc(j.jif_year || "")} ${esc(j.jif_q || "")}">${fmtN(j.jif, 1)}${j.jif_q ? `<small class="jq">${esc(j.jif_q)}</small>` : ""}</td>`;
    if (k === "type") return `<td class="left">${esc(j.type || "journal")}</td>`;
    if (k === "sjr") return `<td class="sjr">${fmtN(j.sjr, 3)}${j.quartile ? `<span class="qb ${j.quartile}">${j.quartile}</span>` : ""}</td>`;
    if (k === "model") return `<td class="left"><span class="mtag ${j.free_route ? "free" : "paid"}" title="${esc(j.model_desc)}">${esc(j.model_label)}</span></td>`;
    if (k === "cc") return `<td>${j.cc ? `<span class="fi fi-${esc(j.cc.toLowerCase())}" title="${esc(j.country || j.cc)}"></span>` : ""}</td>`;
    return `<td>${fmt ? fmt(j[k]) : esc(j[k] ?? "–")}</td>`;
  });
  return `<tr>${cells.join("")}</tr>`;
}

async function runSearch(reset) {
  if (reset) state.offset = 0;
  const res = $("#results"), tbody = $("#jtable tbody");
  syncView();
  if (reset) {
    res.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>';
    tbody.innerHTML = "";
  }
  const p = new URLSearchParams({ q: state.q, sort: state.sort, order: state.order, free_only: state.free,
    oa_only: state.oa, diamond_only: state.diamond, wos_only: state.wos, limit: pageSize(), offset: state.offset });
  if (state.types) p.set("types", state.types);
  if (state.minValue > 0) { p.set("min_metric", state.minMetric); p.set("min_value", state.minValue); }
  if (state.maxPub) p.set("max_pub_days", state.maxPub);
  if (state.maxReview) p.set("max_review_days", state.maxReview);
  for (const k of ["fields", "quartiles", "indexes", "models"]) if (state[k].size) p.set(k, [...state[k]].join(","));
  const data = await (await fetch(`/api/journals?${p}`)).json();
  if (reset) res.innerHTML = "";
  if (state.view === "table") {
    renderTableHead();
    tbody.insertAdjacentHTML("beforeend", data.items.map((j, i) => tableRow(j, state.offset + i + 1)).join("")
      || (reset ? `<tr><td colspan="15" class="left empty">No journals match these filters.</td></tr>` : ""));
  } else {
    if (!data.total) res.innerHTML = `<div class="empty">No journals match these filters. Try removing a filter or ask the AI Advisor.</div>`;
    data.items.forEach((j, i) => res.appendChild(card(j, state.offset + i + 1)));
  }
  const fieldTxt = state.fields.size ? ` in ${[...state.fields].map((f) => META.fields[f]).join(", ")}` : "";
  const sortTxt = COLS().find(([k]) => k === state.sort)?.[1] || $("#sort").selectedOptions[0].text.replace("Rank: ", "");
  $("#count").textContent = `${fmtN(data.total)} ${state.types ? state.types.replace("journal", "journals") : "sources"}${fieldTxt}, sorted by ${sortTxt}${state.order === "asc" ? " (ascending)" : ""}`;
  $("#more").hidden = state.offset + pageSize() >= data.total;
}

/* ---------------- match ---------------- */
$("#matchQ").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) b.classList.toggle("on"); });
$("#matchBtn").addEventListener("click", async () => {
  const text = $("#abstract").value.trim();
  const out = $("#matchResults");
  if (text.length < 10) { out.innerHTML = `<div class="empty">Paste a title, abstract or a few keywords first.</div>`; return; }
  const btn = $("#matchBtn"); btn.disabled = true; btn.textContent = "Matching…";
  out.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div>';
  try {
    const body = {
      text, free_only: $("#matchFree").checked,
      fields: $("#matchField").value ? [$("#matchField").value] : null,
      quartiles: $$("#matchQ button.on").map((b) => b.dataset.v),
    };
    const r = await fetch("/api/recommend", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await r.json();
    out.innerHTML = data.items?.length ? "" : `<div class="empty">No close matches in the catalogue. Try broader keywords, or ask the AI Advisor, which can also search OpenAlex live.</div>`;
    (data.items || []).forEach((j, i) => out.appendChild(card(j, i + 1,
      `<p class="match">Fit ${j.fit}% · matched: ${j.matched_terms.map((t) => `<mark>${esc(t)}</mark>`).join(" ")}</p>`)));
  } finally { btn.disabled = false; btn.textContent = "Find journals"; }
});

/* ---------------- predatory check ---------------- */
$("#checkBtn").addEventListener("click", async () => {
  const body = { name: $("#cName").value, issn: $("#cIssn").value, url: $("#cUrl").value, text: $("#cText").value };
  const out = $("#checkResult");
  if (!Object.values(body).some((v) => v.trim())) { out.innerHTML = `<div class="empty">Enter at least one field.</div>`; return; }
  const btn = $("#checkBtn"); btn.disabled = true; btn.textContent = "Checking OpenAlex & DOAJ…";
  try {
    const r = await (await fetch("/api/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
    const sig = r.signals.map((s) => `<li><span class="dot ${s.type}"></span><span>${esc(s.text)}</span></li>`).join("");
    const help = Object.entries(r.help_links).map(([k, v]) => `<a href="${esc(v)}" target="_blank" rel="noopener">${esc(k)}</a>`).join(" · ");
    out.innerHTML = `<div class="card verdict">
      <div class="gauge"><span class="level ${r.risk_level}">${r.risk_level} risk</span>
        <div class="bar"><i style="left:calc(${r.risk_score}% - 2px)"></i></div><b>${r.risk_score}/100</b></div>
      <ul class="signals">${sig}</ul>
      ${r.matched_journal ? `<p class="small">Catalogue match: <b>${esc(r.matched_journal.title)}</b> · ${esc(r.matched_journal.model_label)}</p>` : ""}
      <p class="small">${esc(r.disclaimer)}</p><p class="small">${help}</p></div>`;
  } catch { out.innerHTML = `<div class="empty">Check failed. Is the server running?</div>`; }
  finally { btn.disabled = false; btn.textContent = "Assess risk"; }
});

/* ---------------- AI advisor chat ---------------- */
let history = store.get("chat", []);
if (window.DOMPurify) DOMPurify.addHook("afterSanitizeAttributes", (n) => { if (n.tagName === "A") { n.setAttribute("target", "_blank"); n.setAttribute("rel", "noopener"); } });
const md = (t) => (window.marked && window.DOMPurify) ? DOMPurify.sanitize(marked.parse(t)) : esc(t).replace(/\n/g, "<br>");
const TOOL_LABEL = { search_journals: "Searching catalogue", recommend_for_manuscript: "Matching manuscript", get_journal: "Reading journal record", check_predatory: "Running predatory check", live_lookup: "Looking up OpenAlex/DOAJ" };

function addMsg(role, html) {
  const el = document.createElement("div");
  el.className = `msg ${role === "user" ? "user" : "bot"}`;
  el.innerHTML = `<div class="bubble"></div>`;
  const b = $(".bubble", el);
  if (role === "user") b.textContent = html; else b.innerHTML = html;
  $("#chatLog").appendChild(el);
  $("#chatLog").scrollTop = $("#chatLog").scrollHeight;
  return b;
}
function renderHistory() { history.forEach((m) => addMsg(m.role, m.role === "user" ? m.content : md(m.content))); }

let busy = false;
async function sendChat(text) {
  text = text.trim(); if (!text || busy) return;
  busy = true; $("#suggest").hidden = true;
  history.push({ role: "user", content: text });
  addMsg("user", text);
  const bubble = addMsg("bot", "");
  bubble.classList.add("typing");
  if (META?.ai_enabled) bubble.innerHTML = `<span class="small">Thinking… AI answers can take up to a minute.</span>`;
  let answer = "", tools = "";
  const paint = () => { bubble.innerHTML = tools + md(answer); $("#chatLog").scrollTop = $("#chatLog").scrollHeight; };
  try {
    const resp = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: history.slice(-20) }) });
    const reader = resp.body.getReader(); const dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const line = buf.slice(0, i).replace(/^data: /, ""); buf = buf.slice(i + 2);
        if (!line) continue;
        const ev = JSON.parse(line);
        if (ev.type === "text") answer += ev.text;
        else if (ev.type === "tool") tools += `<span class="toolchip">⚙ ${esc(TOOL_LABEL[ev.name] || ev.name)}</span>`;
        else if (ev.type === "error") answer += `\n\n> ⚠️ ${ev.text}`;
        paint();
      }
    }
  } catch { answer += "\n\n> ⚠️ Connection lost. Please retry."; paint(); }
  bubble.classList.remove("typing");
  history.push({ role: "assistant", content: answer.trim() || "(no answer)" });
  store.set("chat", history.slice(-30));
  busy = false;
}
$("#chatForm").addEventListener("submit", (e) => { e.preventDefault(); const t = $("#chatInput"); sendChat(t.value); t.value = ""; t.style.height = ""; });
$("#chatInput").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chatForm").requestSubmit(); } });
$("#chatInput").addEventListener("input", (e) => { e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px"; });
$("#suggest").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) sendChat(b.textContent); });
$("#clearChat").addEventListener("click", () => { history = []; store.set("chat", []); $$("#chatLog .msg").slice(1).forEach((m) => m.remove()); $("#suggest").hidden = false; });

/* ---------------- boot ---------------- */
(async function boot() {
  await loadMeta();
  $("#sort").value = state.sort;
  runSearch(true);
  if (history.length) { renderHistory(); $("#suggest").hidden = true; }
  showTab(store.get("tab", "explore"));
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
