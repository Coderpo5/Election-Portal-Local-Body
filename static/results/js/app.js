/* Kerala Local Body Election Results - single page app.
 *
 * All data comes from the Django JSON API (/api/...). Routes live in the URL
 * hash so every view can be bookmarked and the back button works:
 *
 *   #/                      home dashboard
 *   #/districts             district-wise table
 *   #/district/<code>       local bodies of a district
 *   #/lb/<code>             wards of a local body
 *   #/ward/<code>           candidates of a ward
 *   #/front/<code>          wards won / leading by a front
 *   #/uncontested           uncontested wards
 *   #/search?q=...          search local bodies, wards and candidates
 *
 * The local body type filter (Grama / Block / District Panchayat, Municipality,
 * Corporation) is kept in localStorage and applies to every summary view.
 */
(function () {
  "use strict";

  const CONFIG = window.APP_CONFIG || { apiBase: "/api/", election: {} };
  const TYPE_KEY = "lbType";
  const TYPE_SHORT = { "": "All", G: "Grama Panchayat", B: "Block Panchayat", D: "District Panchayat", M: "Municipality", C: "Corporation" };

  const state = {
    type: new URLSearchParams(window.location.search).get("type") || localStorage.getItem(TYPE_KEY) || "",
    summary: null,          // last /api/summary/ response (for the current type)
    homeTab: "district",
    lbFilterDistrict: "all",
    lbSearch: "",
    lbStatus: "all",
    remaining: CONFIG.election.refreshSeconds || 120,
    renderToken: 0,
  };
  if (!(state.type in TYPE_SHORT)) state.type = "";

  // ---------------------------------------------------------------- utils

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n) => Number(n || 0).toLocaleString("en-IN");
  const hasMalayalam = (s) => /[ഀ-ൿ]/.test(s || "");
  const txt = (s) => (hasMalayalam(s) ? `<span class="ml">${esc(s)}</span>` : esc(s));

  // Split into user-perceived characters so Malayalam conjuncts stay whole.
  const segmenter = window.Intl && Intl.Segmenter ? new Intl.Segmenter("ml", { granularity: "grapheme" }) : null;
  const firstGrapheme = (w) => (segmenter ? ([...segmenter.segment(w)][0] || {}).segment : [...w][0]) || "";
  const HONORIFICS = /^(adv|dr|prof|sri|smt|അഡ്വ|ഡോ|പ്രൊഫ)$/i;

  function initials(name) {
    const clean = String(name || "").replace(/\(.*?\)/g, "").replace(/[.\-]/g, " ").trim();
    let parts = clean.split(/\s+/).filter(Boolean);
    if (parts.length > 1 && HONORIFICS.test(parts[0])) parts = parts.slice(1);
    if (!parts.length) return "?";
    // The longest word is usually the given name; initials like "എസ്" are short.
    const main = parts.reduce((a, w) => (w.length > a.length ? w : a), parts[0]);
    if (hasMalayalam(main)) return firstGrapheme(main);
    const other = parts.find((w) => w !== main) || "";
    return (firstGrapheme(main) + firstGrapheme(other)).toUpperCase();
  }

  function spinner() {
    return '<div class="spinner-container"><div class="spinner"></div></div>';
  }

  async function api(path, params) {
    const url = new URL(CONFIG.apiBase + path, window.location.origin);
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "" && v !== "all") url.searchParams.set(k, v);
    });
    const res = await fetch(url, { headers: { Accept: "application/json" } });
    if (res.status === 404) throw new Error("Not found");
    if (!res.ok) throw new Error(`Server error (${res.status})`);
    return res.json();
  }

  // ---------------------------------------------------------------- router

  function parseHash() {
    const raw = window.location.hash.replace(/^#\/?/, "");
    const [path, qs] = raw.split("?");
    const parts = (path || "").split("/").filter(Boolean).map(decodeURIComponent);
    return { route: parts[0] || "home", arg: parts[1] || "", query: Object.fromEntries(new URLSearchParams(qs || "")) };
  }

  function href(route, arg, query) {
    let h = "#/" + (route === "home" ? "" : route) + (arg ? "/" + encodeURIComponent(arg) : "");
    const qs = new URLSearchParams(Object.entries(query || {}).filter(([, v]) => v !== undefined && v !== null && v !== "" && v !== "all"));
    const s = qs.toString();
    return s ? `${h}?${s}` : h;
  }

  function go(route, arg, query) {
    const target = href(route, arg, query);
    if (window.location.hash === target) render();
    else window.location.hash = target;
  }

  // Replace the query string of the current view without adding a history entry.
  function replaceQuery(query) {
    const { route, arg } = parseHash();
    history.replaceState(null, "", href(route, arg, query));
  }

  // ---------------------------------------------------------------- header / footer

  function renderHeader() {
    const e = (state.summary && state.summary.election) || {};
    const name = e.commission_name || CONFIG.election.commissionName || "STATE ELECTION COMMISSION";
    const st = e.state_name || CONFIG.election.stateName || "KERALA";
    $("header").innerHTML = `
    <div class="header-wrapper">
      <div class="header-top">
        <div class="header-container">
          <a class="header-left" href="#/">
            <div class="emblem">SEC</div>
            <div class="commission-info">
              <div class="state-name">${esc(name)}</div>
              <div class="commission-state">${esc(st)}</div>
            </div>
          </a>
          <div class="header-center"><a class="commission-name" href="#/">Election Results</a></div>
          <div class="header-right">
            <a class="portal-link" href="${esc(CONFIG.portalUrl || "/")}">All elections</a>
            <div class="refresh-timer">
              <span class="timer-label">Auto Refresh in:</span>
              <span class="timer-value" id="timer-value">${formatTime(state.remaining)}</span>
            </div>
          </div>
        </div>
      </div>
      <div class="header-bottom">
        <div class="header-container-bottom">
          <div class="disclaimer-section">
            <span class="disclaimer-label">Disclaimer:</span>
            <span class="disclaimer-text">${esc(e.disclaimer || "")}</span>
          </div>
          <div class="info-section">
            <span class="info-label">Last Updated:</span>
            <span class="info-value" id="last-updated">${esc(lastUpdated())}</span>
          </div>
        </div>
      </div>
    </div>`;
  }

  function lastUpdated() {
    const e = state.summary && state.summary.election;
    if (!e) return "Loading...";
    if (e.source_updated_at) return e.source_updated_at;
    if (e.imported_at) return new Date(e.imported_at).toLocaleString("en-IN");
    return "Not imported yet";
  }

  function renderFooter() {
    const e = (state.summary && state.summary.election) || {};
    const src = e.source_url ? `<a href="${esc(e.source_url)}" target="_blank" rel="noopener">${esc(e.source_url.replace(/^https?:\/\//, "").replace(/\/$/, ""))}</a>` : "";
    $("footer").innerHTML = `
    <footer class="footer">
      <div class="footer-inner">
        <span class="footer-sec">${esc(e.name || CONFIG.election.name || "")}</span>
        ${src ? `<span class="footer-sep">|</span><span>Data source: ${src}</span>` : ""}
        <span class="footer-sep">|</span><span>Last Updated: ${esc(lastUpdated())}</span>
        <span class="footer-sep">|</span><a href="${esc(CONFIG.adminUrl || "/admin/")}">Admin</a>
      </div>
      <div class="footer-copy">Results are imported from the source system and shown as reported; refer to the Returning Officer's declaration for official results.</div>
    </footer>`;
  }

  function formatTime(s) {
    s = Math.max(0, s | 0);
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }

  function startCountdown() {
    setInterval(() => {
      state.remaining -= 1;
      if (state.remaining <= 0) {
        state.remaining = (state.summary && state.summary.election.refresh_seconds) || CONFIG.election.refreshSeconds || 120;
        render({ silent: true });
      }
      const t = $("timer-value");
      if (t) t.textContent = formatTime(state.remaining);
    }, 1000);
  }

  // ---------------------------------------------------------------- shared pieces

  function breadcrumb(trail) {
    let html = '<div class="breadcrumb"><a href="#/">Home</a>';
    trail.forEach((item, i) => {
      html += '<span class="separator">/</span>';
      html += item.href && i < trail.length - 1 ? `<a href="${item.href}">${txt(item.label)}</a>` : `<span>${txt(item.label)}</span>`;
    });
    return html + "</div>";
  }

  function navButtons() {
    return `<div class="nav-row"><a class="home-btn" href="#/">Home</a><button class="home-btn" data-action="back">&#8592; Back</button></div>`;
  }

  function typeTabs() {
    const types = (state.summary && state.summary.types) || [];
    const all = types.reduce((s, t) => s + t.local_bodies, 0);
    let html = '<div class="type-tabs" role="tablist">';
    html += `<button class="type-tab ${state.type === "" ? "active" : ""}" data-type="">All Local Bodies<span class="count">(${num(all)})</span></button>`;
    types.forEach((t) => {
      html += `<button class="type-tab ${state.type === t.code ? "active" : ""}" data-type="${t.code}">${esc(t.label)}<span class="count">(${num(t.local_bodies)})</span></button>`;
    });
    return html + "</div>";
  }

  function frontChip(front, label) {
    if (!front) return '<span class="muted">-</span>';
    return `<a class="front-chip" style="background:${esc(front.color)}" href="${href("front", front.code)}">${esc(label || front.code)}</a>`;
  }

  function fronts() {
    return (state.summary && state.summary.fronts) || [];
  }

  function table(title, headers, rows, opts = {}) {
    const right = opts.badge !== undefined ? `<span class="count-badge">${opts.badge}</span>` : "";
    let html = `<div class="table-wrapper"><div class="table-header ${opts.headerClass || ""}"><span>${title}</span>${right}</div>`;
    if (!rows.length) {
      return html + `<div class="no-data"><p>${esc(opts.empty || "No data available")}</p></div></div>`;
    }
    html += '<div class="table-scroll"><table><thead><tr>';
    headers.forEach((h) => {
      const [label, cls] = Array.isArray(h) ? h : [h, ""];
      html += `<th class="${cls}">${label}</th>`;
    });
    html += "</tr></thead><tbody>" + rows.join("") + "</tbody></table></div>";
    if (opts.footer) html += opts.footer;
    return html + "</div>";
  }

  function statusBadge(status) {
    if (status === "declared") return '<span class="badge badge-declared">DECLARED</span>';
    if (status === "counting") return '<span class="badge badge-leading">COUNTING</span>';
    return '<span class="badge badge-pending">PENDING</span>';
  }

  function contestBadge(w) {
    if (w.uncontested) return '<span class="badge badge-uncontested">UNCONTESTED</span>';
    if (w.candidate_count > 1) return '<span class="badge badge-contested">CONTESTED</span>';
    return '<span class="badge badge-pending">PENDING</span>';
  }

  function leaderCell(leader, majority) {
    if (!leader) return '<span class="muted">Awaiting results</span>';
    if (leader.state === "tie") return `<span class="badge badge-yellow">TIE (${leader.seats} each)</span>`;
    const label = leader.state === "majority" ? `${leader.code} - ${leader.seats}` : `${leader.code} - ${leader.seats}*`;
    const title = leader.state === "majority" ? `Majority (${majority} needed)` : `Single largest front, short of majority (${majority} needed)`;
    return `<span title="${esc(title)}">${frontChip(leader, label)}</span>`;
  }

  function seatCells(seats) {
    return fronts().map((f) => `<td class="num seat-cell" style="color:${esc(f.color)}">${num((seats || {})[f.code])}</td>`).join("");
  }

  function seatHeaders() {
    return fronts().map((f) => [esc(f.code), "num"]);
  }

  function seatBar(frontRows, total, majority) {
    if (!total) return "";
    let bar = '<div class="seat-bar">';
    frontRows.forEach((f) => {
      const n = f.total !== undefined ? f.total : f.n;
      if (!n) return;
      bar += `<div style="width:${(n * 100) / total}%;background:${esc(f.color)}" title="${esc(f.code)}: ${n}">${n}</div>`;
    });
    if (majority) bar += `<span class="majority-line" style="left:${(majority * 100) / total}%" title="Majority: ${majority}"></span>`;
    bar += "</div><div class=\"seat-legend\">";
    frontRows.forEach((f) => {
      const n = f.total !== undefined ? f.total : f.n;
      bar += `<span class="legend-item"><span class="legend-color" style="background:${esc(f.color)}"></span>${esc(f.code)}: ${num(n)}</span>`;
    });
    if (majority) bar += `<span class="legend-item muted">| Majority mark: ${majority}</span>`;
    return bar + "</div>";
  }

  function errorBox(err) {
    return `${navButtons()}<div class="error-box"><strong>Could not load this page.</strong> ${esc(err.message || err)}</div>`;
  }

  async function loadSummary() {
    state.summary = await api("summary/", { type: state.type });
    return state.summary;
  }

  // ---------------------------------------------------------------- doughnut

  function drawDoughnut(canvas, data, onHover) {
    const dpr = window.devicePixelRatio || 1;
    const size = canvas.clientWidth || 300;
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    const cx = size / 2, cy = size / 2, r = size / 2 - 8, inner = r * 0.58;
    const total = data.reduce((s, d) => s + d.value, 0);
    const arcs = [];
    let start = -Math.PI / 2;
    data.forEach((d, i) => {
      const angle = total ? (d.value / total) * Math.PI * 2 : 0;
      arcs.push({ start, end: start + angle, i });
      start += angle;
    });

    function paint(hovered) {
      ctx.clearRect(0, 0, size, size);
      if (!total) {
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.arc(cx, cy, inner, Math.PI * 2, 0, true);
        ctx.fillStyle = "#e5e7eb";
        ctx.fill();
        return;
      }
      arcs.forEach((a) => {
        if (a.end === a.start) return;
        const grow = a.i === hovered ? 6 : 0;
        ctx.beginPath();
        ctx.arc(cx, cy, r + grow - 6, a.start, a.end);
        ctx.arc(cx, cy, inner, a.end, a.start, true);
        ctx.closePath();
        ctx.fillStyle = data[a.i].color;
        ctx.fill();
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = 2;
        ctx.stroke();
      });
    }
    paint(-1);

    canvas.onmousemove = (ev) => {
      const rect = canvas.getBoundingClientRect();
      const x = ev.clientX - rect.left - cx, y = ev.clientY - rect.top - cy;
      const dist = Math.sqrt(x * x + y * y);
      let ang = Math.atan2(y, x);
      if (ang < -Math.PI / 2) ang += Math.PI * 2;
      const hit = dist >= inner && dist <= r ? arcs.find((a) => ang >= a.start && ang < a.end) : null;
      paint(hit ? hit.i : -1);
      onHover(hit ? hit.i : -1, ev);
    };
    canvas.onmouseleave = () => { paint(-1); onHover(-1); };
    return paint;
  }

  // ---------------------------------------------------------------- views

  async function viewHome() {
    const s = await loadSummary();
    const t = s.totals;
    const typeLabel = state.type ? TYPE_SHORT[state.type] : "All Local Bodies";
    const chartData = s.fronts.map((f) => ({ label: f.code, value: f.total, color: f.color, front: f }));
    const decl = t.total ? Math.round((t.declared * 100) / t.total) : 0;

    const cards = s.fronts.map((f) => `
      <a class="party-card" style="background:${esc(f.color)}" href="${href("front", f.code)}">
        <div class="party-name">${esc(f.code)}</div>
        <div class="party-full">${esc(f.name)}</div>
        <div class="party-won">${num(f.won)}</div>
        <div class="party-label">Seats Won</div>
        ${f.leading ? `<div class="party-extra">+${num(f.leading)} leading</div>` : ""}
      </a>`).join("");

    const control = s.fronts.map((f) => `
      <a class="control-item" href="${href("front", f.code)}">
        <div class="ci-code" style="color:${esc(f.color)}">${esc(f.code)}</div>
        <div class="ci-num" style="color:${esc(f.color)}">${num(f.lb_majority)}</div>
        <div class="ci-sub">majority${f.lb_largest ? ` &middot; +${num(f.lb_largest)} largest` : ""}</div>
      </a>`).join("") + (s.lb_tie ? `<div class="control-item"><div class="ci-code">TIE</div><div class="ci-num">${num(s.lb_tie)}</div><div class="ci-sub">no single leader</div></div>` : "");

    $("content").innerHTML = `
      <div class="page-title"><h1>${esc(s.election.state_name)} <span>${esc(s.election.name)}</span> Results</h1></div>
      ${typeTabs()}
      <div class="home-layout">
        <div class="home-left">
          <div class="chart-wrapper">
            <div class="chart-header">${esc(typeLabel)} - Front Wise Seats</div>
            <div class="chart-body">
              <div class="chart-canvas-wrap">
                <canvas id="doughnut-chart"></canvas>
                <div class="chart-center"><div class="num">${num(t.declared + s.fronts.reduce((a, f) => a + f.leading, 0))}</div><div class="lbl">of ${num(t.total)} wards</div></div>
              </div>
              <div id="chart-tooltip" class="chart-tooltip"></div>
              <div class="chart-legend">${chartData.map((d) => `<a class="legend-item" href="${href("front", d.label)}"><span class="legend-color" style="background:${esc(d.color)}"></span>${esc(d.label)} (${num(d.value)})</a>`).join("")}</div>
            </div>
          </div>
        </div>
        <div class="home-right">
          <a class="stats-card" href="#/districts">
            <div class="stats-number">${num(t.declared)} / ${num(t.total)}</div>
            <div class="stats-label">Wards Declared &middot; ${esc(typeLabel)} (${num(t.local_bodies)} local bodies)</div>
            <div class="stats-progress"><div style="width:${decl}%"></div></div>
            <div class="stats-uncontested-bar" data-href="#/uncontested">
              <span class="uncontested-pill">UNCONTESTED</span>
              <span>${num(t.uncontested)} Uncontested Seats</span><span>&#8594;</span>
            </div>
            <div class="stats-link">VIEW DISTRICT WISE RESULT &#8594;</div>
          </a>
          <div class="cards-grid">${cards}</div>
          <div class="control-card">
            <div class="control-head">Local Bodies Controlled (${esc(typeLabel)})</div>
            <div class="control-grid">${control}</div>
          </div>
        </div>
      </div>
      <div id="home-tables"></div>`;

    const canvas = $("doughnut-chart");
    const tip = $("chart-tooltip");
    drawDoughnut(canvas, chartData, (i, ev) => {
      if (i < 0) { tip.style.opacity = 0; return; }
      const d = chartData[i];
      const total = chartData.reduce((a, x) => a + x.value, 0);
      tip.innerHTML = `<strong>${esc(d.front.name)}</strong>: ${num(d.value)} (${total ? ((d.value * 100) / total).toFixed(1) : 0}%)`;
      const box = canvas.parentElement.parentElement.getBoundingClientRect();
      tip.style.left = `${ev.clientX - box.left + 12}px`;
      tip.style.top = `${ev.clientY - box.top + 12}px`;
      tip.style.opacity = 1;
    });
    canvas.style.cursor = "pointer";
    canvas.addEventListener("click", (ev) => {
      // Clicking a slice opens that front.
      const rect = canvas.getBoundingClientRect();
      const size = canvas.clientWidth, cx = size / 2;
      const x = ev.clientX - rect.left - cx, y = ev.clientY - rect.top - cx;
      let ang = Math.atan2(y, x);
      if (ang < -Math.PI / 2) ang += Math.PI * 2;
      const total = chartData.reduce((a, d) => a + d.value, 0);
      let start = -Math.PI / 2;
      for (const d of chartData) {
        const end = start + (total ? (d.value / total) * Math.PI * 2 : 0);
        if (ang >= start && ang < end) { go("front", d.label); return; }
        start = end;
      }
    });

    await renderHomeTables();
  }

  async function renderHomeTables() {
    const box = $("home-tables");
    if (!box) return;
    const s = state.summary;
    const tab = state.homeTab;
    const tabs = `
      <div class="home-table-tabs-wrap">
        <div class="home-table-tabs" role="tablist">
          <button class="home-table-tab-btn ${tab === "district" ? "active" : ""}" data-home-tab="district">District Wise Result (${s.districts.length})</button>
          <button class="home-table-tab-btn ${tab === "lb" ? "active" : ""}" data-home-tab="lb">Local Body Wise Result (${num(s.totals.local_bodies)})</button>
          <button class="home-table-tab-btn ${tab === "party" ? "active" : ""}" data-home-tab="party">Party Wise Result</button>
        </div>
        <form class="inline-filters" data-search-form style="flex-wrap:nowrap">
          <input class="filter-search-input" name="q" placeholder="Search local body, ward or candidate..." style="min-width:260px">
          <button class="home-btn" style="margin:0" type="submit">Search</button>
        </form>
      </div>`;

    if (tab === "district") {
      box.innerHTML = tabs + districtTable(s.districts);
    } else if (tab === "lb") {
      box.innerHTML = tabs + spinner();
      const data = await api("local-bodies/", { type: state.type });
      if (!$("home-tables") || state.homeTab !== "lb") return;
      box.innerHTML = tabs + `<div id="lb-filters"></div><div id="lb-table"></div>`;
      state.lbRows = data.results;
      renderLbTable();
    } else {
      box.innerHTML = tabs + spinner();
      const data = await api("parties/", { type: state.type });
      if (!$("home-tables") || state.homeTab !== "party") return;
      box.innerHTML = tabs + partyTable(data);
    }
  }

  function districtTable(districts) {
    const rows = districts.map((d) => `
      <tr class="clickable-row" data-href="${href("district", d.code)}">
        <th>${esc(d.name)}</th>
        <td class="num"><span class="badge badge-blue">${num(d.local_bodies)}</span></td>
        <td class="num"><span class="badge badge-blue">${num(d.total)}</span></td>
        <td class="num"><span class="badge badge-yellow">${num(d.counting)}</span></td>
        <td class="num"><span class="badge badge-green">${num(d.declared)}</span></td>
        ${seatCells(d.seats)}
      </tr>`);
    return table("DISTRICT WISE RESULT", ["Name of District", ["Local Bodies", "num"], ["Total Wards", "num"], ["Counting", "num"], ["Declared", "num"], ...seatHeaders()],
      rows, { badge: `Districts: ${districts.length}` });
  }

  function renderLbTable() {
    const rows = state.lbRows || [];
    const districts = [...new Map(rows.map((r) => [r.district.code, r.district.name])).entries()];
    const q = state.lbSearch.trim().toLowerCase();
    const shown = rows.filter((r) => (state.lbFilterDistrict === "all" || r.district.code === state.lbFilterDistrict)
      && (!q || r.name.toLowerCase().includes(q)));
    const filters = $("lb-filters");
    if (filters && !filters.firstChild) {
      filters.innerHTML = `
        <div class="filter-bar">
          <div class="filter-group"><label class="filter-label">District</label>
            <select class="filter-select" id="lb-district">
              <option value="all">All Districts (${rows.length})</option>
              ${districts.map(([c, n]) => `<option value="${esc(c)}" ${state.lbFilterDistrict === c ? "selected" : ""}>${esc(n)} (${rows.filter((r) => r.district.code === c).length})</option>`).join("")}
            </select></div>
          <div class="filter-group filter-search-group"><label class="filter-label">Filter by name</label>
            <input class="filter-search-input" id="lb-search" placeholder="Type a local body name..." value="${esc(state.lbSearch)}"></div>
        </div>`;
      $("lb-district").addEventListener("change", (e) => { state.lbFilterDistrict = e.target.value; renderLbTable(); });
      $("lb-search").addEventListener("input", (e) => { state.lbSearch = e.target.value; renderLbTable(); });
    }
    $("lb-table").innerHTML = lbTable(shown, { showDistrict: true, title: "LOCAL BODY WISE RESULT" });
  }

  function lbTable(rows, opts) {
    const body = rows.map((r) => `
      <tr class="clickable-row" data-href="${href("lb", r.code)}">
        <th>${esc(r.name)}</th>
        <td>${esc(r.type_label)}</td>
        ${opts.showDistrict ? `<td>${esc(r.district.name)}</td>` : ""}
        <td class="num"><span class="badge badge-blue">${num(r.total)}</span></td>
        <td class="num"><span class="badge badge-yellow">${num(r.counting)}</span></td>
        <td class="num"><span class="badge badge-green">${num(r.declared)}</span></td>
        ${seatCells(r.seats)}
        <td>${leaderCell(r.leader, r.majority_mark)}</td>
      </tr>`);
    const headers = ["Local Body", "Type", ...(opts.showDistrict ? ["District"] : []), ["Total Wards", "num"], ["Counting", "num"], ["Declared", "num"], ...seatHeaders(), "Leading Front"];
    return table(opts.title, headers, body, {
      badge: `Local Bodies: ${rows.length}`, empty: "No local bodies match the filters.",
      footer: '<div class="pager muted" style="font-size:0.75rem">* single largest front, short of a majority</div>',
    });
  }

  function partyTable(data) {
    const rows = data.results.map((p, i) => `
      <tr>
        <td>${i + 1}</td>
        <th>${esc(p.code)}${p.name && p.name !== p.code ? `<div class="muted" style="font-weight:400;font-size:0.75rem">${esc(p.name)}</div>` : ""}</th>
        <td>${frontChip(p.front)}</td>
        <td class="num">${num(p.contested)}</td>
        <td class="num"><span class="badge badge-green">${num(p.won)}</span></td>
        <td class="num">${p.leading ? `<span class="badge badge-leading">${num(p.leading)}</span>` : "0"}</td>
      </tr>`);
    const cov = data.coverage;
    const note = cov.with_candidates < cov.wards
      ? `<div class="notice">Party details are available for ${num(cov.with_candidates)} of ${num(cov.wards)} wards so far (candidate lists are still being imported). Front-wise totals above cover every ward.</div>`
      : "";
    return note + table("PARTY WISE RESULT", ["#", "Party", "Front", ["Candidates", "num"], ["Won", "num"], ["Leading", "num"]], rows,
      { badge: `Parties: ${rows.length}`, empty: "Party details have not been imported yet." });
  }

  async function viewDistricts() {
    const s = await loadSummary();
    $("content").innerHTML = `${navButtons()}${breadcrumb([{ label: "Districts" }])}${typeTabs()}${districtTable(s.districts)}`;
  }

  async function viewDistrict(code) {
    if (!state.summary) await loadSummary();
    const d = await api(`districts/${encodeURIComponent(code)}/`, { type: state.type });
    const t = d.totals;
    $("content").innerHTML = `
      ${navButtons()}
      ${breadcrumb([{ label: d.district.name }])}
      ${typeTabs()}
      <div class="summary-card">
        <div class="summary-top">
          <div><div class="summary-title">${esc(d.district.name)} District</div>
            <div class="summary-meta">${esc(state.type ? TYPE_SHORT[state.type] : "All local bodies")} &middot; ${num(t.local_bodies)} local bodies</div></div>
          <div class="summary-stats">
            <div class="stat-pill"><b>${num(t.total)}</b><span>Wards</span></div>
            <div class="stat-pill"><b>${num(t.declared)}</b><span>Declared</span></div>
            <div class="stat-pill"><b>${num(t.counting)}</b><span>Counting</span></div>
          </div>
        </div>
        ${seatBar(d.fronts, t.total)}
        <div class="seat-legend" style="margin-top:0.75rem">
          <strong style="font-size:0.8rem">Local bodies with majority:</strong>
          ${d.fronts.map((f) => `<span class="legend-item"><span class="legend-color" style="background:${esc(f.color)}"></span>${esc(f.code)}: ${num(f.lb_majority)}${f.lb_largest ? ` (+${num(f.lb_largest)})` : ""}</span>`).join("")}
        </div>
      </div>
      ${lbTable(d.local_bodies, { showDistrict: false, title: `LOCAL BODY WISE RESULT - ${esc(d.district.name.toUpperCase())}` })}`;
  }

  async function viewLocalBody(code, query) {
    if (!state.summary) await loadSummary();
    const d = await api(`local-bodies/${encodeURIComponent(code)}/`);
    const lb = d.local_body;
    const status = query.status || "all";
    const counts = { all: d.wards.length, pending: 0, counting: 0, declared: 0 };
    d.wards.forEach((w) => { counts[w.status] = (counts[w.status] || 0) + 1; });
    const shown = status === "all" ? d.wards : d.wards.filter((w) => w.status === status);
    const leader = lb.leader;
    let leaderNote = "Awaiting results";
    if (leader) {
      leaderNote = leader.state === "majority"
        ? `<span style="color:${esc(leader.color)}">${esc(leader.name)} (${esc(leader.code)})</span> has a majority with ${leader.seats} of ${lb.total} seats`
        : leader.state === "tie" ? `No single front leads (tie at ${leader.seats} seats)`
          : `<span style="color:${esc(leader.color)}">${esc(leader.code)}</span> is the single largest front with ${leader.seats} seats (majority: ${lb.majority_mark})`;
    }
    const rows = shown.map((w) => `
      <tr class="clickable-row" data-href="${href("ward", w.code)}">
        <th>${w.number}. ${txt(w.name)}</th>
        <td>${contestBadge(w)}</td>
        <td>${statusBadge(w.status)}</td>
        <td>${frontChip(w.front)}</td>
        <td>${txt(w.candidate) || '<span class="muted">-</span>'}</td>
        <td>${esc(w.party || "")}</td>
        <td class="num">${w.votes ? num(w.votes) : "-"}</td>
        <td class="num">${w.runner_candidate ? `<span class="margin-pill">+${num(w.margin)}</span>` : "-"}</td>
      </tr>`);
    $("content").innerHTML = `
      ${navButtons()}
      <div class="breadcrumb-filter-row">
        ${breadcrumb([{ label: lb.district.name, href: href("district", lb.district.code) }, { label: lb.name }])}
        <div class="inline-filters"><label class="filter-label" for="ward-status">Status:</label>
          <select id="ward-status" class="filter-select">
            ${["all", "pending", "counting", "declared"].map((k) => `<option value="${k}" ${status === k ? "selected" : ""}>${k[0].toUpperCase() + k.slice(1)} (${counts[k] || 0})</option>`).join("")}
          </select></div>
      </div>
      <div class="summary-card">
        <div class="summary-top">
          <div><div class="summary-title">${esc(lb.name)}</div>
            <div class="summary-meta">${esc(lb.type_label)} &middot; ${esc(lb.district.name)} District &middot; ${num(lb.total)} wards &middot; Majority: ${lb.majority_mark}</div></div>
          <div class="summary-stats">
            <div class="stat-pill"><b>${num(d.totals.declared)}</b><span>Declared</span></div>
            <div class="stat-pill"><b>${num(d.totals.counting)}</b><span>Counting</span></div>
          </div>
        </div>
        ${seatBar(d.fronts, lb.total, lb.majority_mark)}
        <div class="leader-note">${leaderNote}</div>
      </div>
      ${table(`WARD WISE RESULT - ${esc(lb.name.toUpperCase())}`, ["Ward", "Contest", "Status", "Winning Front", "Winning / Leading Candidate", "Party", ["Votes", "num"], ["Margin", "num"]], rows,
        { badge: `Wards: ${shown.length}`, empty: "No wards found for the selected status." })}`;
    $("ward-status").addEventListener("change", (e) => { replaceQuery({ status: e.target.value }); render(); });
  }

  async function viewWard(code) {
    if (!state.summary) await loadSummary();
    const d = await api(`wards/${encodeURIComponent(code)}/`);
    const w = d.ward;
    const cands = d.candidates;
    const declared = w.status === "declared";
    const topVotes = cands.length ? cands[0].votes : 0;
    const second = cands.length > 1 ? cands[1].votes : null;
    const uncontested = w.uncontested && cands.length <= 1;
    const title = `
      <div class="candidate-header-wrap">
        <h1>Ward ${w.number}: ${txt(w.name)} ${uncontested ? '<span class="badge badge-uncontested">UNCONTESTED</span>' : '<span class="badge badge-contested">CONTESTED</span>'}</h1>
        <div class="summary-meta">${esc(d.local_body.name)} (${esc(d.local_body.type_label)}) &middot; ${esc(d.district.name)} District</div>
        <div class="candidate-header-pills">
          ${declared ? '<span class="badge badge-declared">RESULT DECLARED</span>' : w.status === "counting" ? '<span class="badge badge-leading">COUNTING IN PROGRESS</span>' : '<span class="badge badge-pending">RESULT PENDING</span>'}
          <span class="cand-meta-pill">Contestants: <strong>${d.candidates_complete ? cands.length : num(w.candidate_count)}</strong></span>
          ${d.total_votes ? `<span class="cand-meta-pill">${d.candidates_complete ? "Total Votes Polled" : "Votes (top two)"}: <strong>${num(d.total_votes)}</strong></span>` : ""}
          ${w.front ? `<span class="cand-meta-pill">${declared ? "Won by" : "Leading"}: ${frontChip(w.front)}</span>` : ""}
        </div>
      </div>`;

    let cards = "";
    if (!cands.length) {
      cards = '<div class="no-data"><p>No candidate data available</p></div>';
    } else {
      cards = `<div class="candidate-grid ${cands.length === 1 ? "single" : ""}">` + cands.map((c, i) => {
        const isTop = i === 0 && topVotes > 0;
        const color = (c.front && c.front.color) || "#64748b";
        let cls = "", ribbon = "", rank = "", badge = "", margin = "";
        if (uncontested) {
          cls = "uncontested"; ribbon = '<div class="ribbon uncontested">WON UNCONTESTED</div>'; rank = "winner";
          badge = '<div class="status-badge status-won">ELECTED UNOPPOSED</div>';
        } else if (isTop && declared) {
          cls = "winner"; ribbon = '<div class="ribbon">WINNER</div>'; rank = "winner";
          badge = '<div class="status-badge status-won">WON</div>';
          if (second !== null) margin = `<div class="vote-margin-note margin-won">Margin: +${num(c.votes - second)} votes</div>`;
        } else if (isTop) {
          cls = "leading"; ribbon = '<div class="ribbon leading">LEADING</div>'; rank = "leading";
          badge = '<div class="status-badge status-leading">LEADING</div>';
          if (second !== null) margin = `<div class="vote-margin-note margin-won">Leading by +${num(c.votes - second)} votes</div>`;
        } else if (topVotes > 0) {
          badge = `<div class="status-badge ${declared ? "status-lost" : "status-pending"}">${declared ? "LOST" : "TRAILING"}</div>`;
          margin = `<div class="vote-margin-note margin-behind">Behind by -${num(topVotes - c.votes)} votes</div>`;
        } else {
          badge = '<div class="status-badge status-pending">AWAITING COUNT</div>';
        }
        const green = cls === "winner" || cls === "uncontested";
        return `
          <div class="candidate-card ${cls}">
            ${ribbon}
            <div class="rank-badge ${rank}">${i + 1}</div>
            <div class="avatar ml" style="background:${esc(color)}">${esc(initials(c.name))}</div>
            <div class="candidate-name">${txt(c.name)}</div>
            <div class="candidate-party">
              ${c.party ? `<span class="party-badge-code" title="${esc(c.party_name || c.party)}">${esc(c.party)}</span>` : ""}
              ${c.front ? frontChip(c.front) : ""}
              ${!c.party && !c.front ? '<span class="muted" style="font-size:0.75rem">Party not available</span>' : ""}
            </div>
            ${c.party_name && c.party_name !== c.party ? `<div class="muted" style="font-size:0.72rem;margin-top:0.2rem">${esc(c.party_name)}</div>` : ""}
            <div class="vote-info">
              <div class="vote-stats-row">
                <div class="vote-stat-block"><span class="stat-label">Votes Secured</span><span class="stat-value ${green ? "green" : cls === "leading" ? "amber" : ""}">${uncontested ? "-" : num(c.votes)}</span></div>
                <div class="vote-stat-block right"><span class="stat-label">Vote Share</span><span class="stat-value ${green ? "green" : cls === "leading" ? "amber" : ""}">${uncontested || !d.candidates_complete ? "-" : c.share.toFixed(2) + "%"}</span></div>
              </div>
              ${!uncontested && d.candidates_complete ? `<div class="vote-bar"><div style="width:${c.share}%;background:${esc(color)}"></div></div>` : ""}
              ${badge}${margin}
            </div>
          </div>`;
      }).join("") + "</div>";
    }

    $("content").innerHTML = `
      ${navButtons()}
      ${breadcrumb([
        { label: d.district.name, href: href("district", d.district.code) },
        { label: d.local_body.name, href: href("lb", d.local_body.code) },
        { label: `Ward ${w.number} ${w.name}` },
      ])}
      ${title}
      ${d.candidates_complete ? "" : '<div class="notice">Only the leading candidate and runner-up are available for this ward until its full candidate list is imported (<code>manage.py import_kerala_trend --candidates-only</code>).</div>'}
      ${cards}`;
  }

  async function viewFront(code, query) {
    if (!state.summary) await loadSummary();
    const params = { type: state.type, district: query.district, local_body: query.local_body, q: query.q };
    const [won, leading] = await Promise.all([
      api(`fronts/${encodeURIComponent(code)}/`, { ...params, status: "declared", page: query.page }),
      api(`fronts/${encodeURIComponent(code)}/`, { ...params, status: "counting", page: query.lpage }),
    ]);
    const f = won.front;
    const s = won.summary;
    const typeLabel = state.type ? TYPE_SHORT[state.type] : "All Local Bodies";

    const filters = `
      <form class="filter-bar" id="front-filters">
        <div class="filter-group"><label class="filter-label">District</label>
          <select class="filter-select" name="district">
            <option value="all">All Districts</option>
            ${won.filters.districts.map((d) => `<option value="${esc(d.code)}" ${query.district === d.code ? "selected" : ""}>${esc(d.name)} (${num(d.count)})</option>`).join("")}
          </select></div>
        <div class="filter-group"><label class="filter-label">Local Body</label>
          <select class="filter-select" name="local_body" ${query.district ? "" : "disabled"}>
            <option value="all">${query.district ? "All Local Bodies" : "Select a district first"}</option>
            ${won.filters.local_bodies.map((l) => `<option value="${esc(l.code)}" ${query.local_body === l.code ? "selected" : ""}>${esc(l.name)} - ${esc(l.type_label)} (${num(l.count)})</option>`).join("")}
          </select></div>
        <div class="filter-group filter-search-group"><label class="filter-label">Search</label>
          <input class="filter-search-input" name="q" value="${esc(query.q || "")}" placeholder="Search ward, candidate or local body..."></div>
        <button class="home-btn" style="margin:0" type="submit">Apply</button>
        ${query.district || query.q ? `<a class="home-btn" style="margin:0;background:#64748b" href="${href("front", code)}">Clear</a>` : ""}
      </form>`;

    const rowsFor = (data, pageKey, isLeading) => data.results.map((w, i) => `
      <tr class="clickable-row" data-href="${href("ward", w.code)}">
        <td>${(data.page - 1) * 100 + i + 1}</td>
        <th>${w.number}. ${txt(w.name)}</th>
        <td>${esc(w.district.name)}</td>
        <td>${esc(w.local_body.name)} <span class="muted" style="font-size:0.72rem">(${esc(w.local_body.type_label)})</span></td>
        <td>${txt(w.candidate)}</td>
        <td>${esc(w.party || "-")}</td>
        <td class="num">${num(w.votes)}</td>
        <td class="num">${w.runner_candidate ? `<span class="margin-pill">+${num(w.margin)}</span>` : (w.uncontested ? '<span class="badge badge-uncontested">UNCONTESTED</span>' : "-")}</td>
        ${isLeading ? '<td><span class="badge badge-leading">LEADING</span></td>' : ""}
      </tr>`);

    const pager = (data, key) => data.pages > 1 ? `
      <div class="pager">
        <button data-page-key="${key}" data-page="${data.page - 1}" ${data.page <= 1 ? "disabled" : ""}>&#8592; Prev</button>
        <span>Page ${data.page} of ${data.pages}</span>
        <button data-page-key="${key}" data-page="${data.page + 1}" ${data.page >= data.pages ? "disabled" : ""}>Next &#8594;</button>
      </div>` : "";

    const headers = ["#", "Ward", "District", "Local Body", "Candidate", "Party", ["Votes", "num"], ["Margin", "num"]];
    const leadingHtml = leading.count ? table(`Wards Currently Leading by ${esc(f.code)}`, [...headers, "Status"], rowsFor(leading, "lpage", true),
      { badge: num(leading.count), headerClass: "leading", footer: pager(leading, "lpage") }) : "";

    $("content").innerHTML = `
      ${navButtons()}
      ${breadcrumb([{ label: `Front: ${f.code}` }])}
      ${typeTabs()}
      <div class="party-summary-card" style="border-color:${esc(f.color)}">
        <div class="party-summary-left" style="background:${esc(f.color)}">
          <div class="party-summary-name">${esc(f.code)}</div>
          <div class="party-summary-fullname">${esc(f.name)}</div>
          <div class="party-summary-fullname">${esc(typeLabel)}</div>
        </div>
        <div class="party-summary-stats">
          <div class="pss-item"><span class="pss-num">${num(s.won)}</span><span class="pss-label">Seats Won</span></div>
          <div class="pss-item"><span class="pss-num leading">${num(s.leading)}</span><span class="pss-label">Currently Leading</span></div>
          <div class="pss-item"><span class="pss-num">${num(s.lb_majority)}</span><span class="pss-label">Local Bodies (Majority)</span></div>
          <div class="pss-item"><span class="pss-num">${num(s.local_bodies)}</span><span class="pss-label">Local Bodies with Seats</span></div>
          <div class="pss-item"><span class="pss-num">${num(s.districts)}</span><span class="pss-label">Districts</span></div>
        </div>
      </div>
      ${filters}
      ${leadingHtml}
      ${table(`Wards Won by ${esc(f.code)}`, headers, rowsFor(won, "page", false),
        { badge: num(won.count), empty: (query.district || query.q) ? "No wards found for selected filters." : "THIS FRONT HAS NOT WON ANY SEAT YET...", footer: pager(won, "page") })}`;

    const form = $("front-filters");
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      go("front", code, { district: fd.get("district"), local_body: fd.get("local_body"), q: (fd.get("q") || "").trim() });
    });
    form.district.addEventListener("change", () => go("front", code, { district: form.district.value, q: query.q }));
    form.local_body.addEventListener("change", () => go("front", code, { district: query.district, local_body: form.local_body.value, q: query.q }));
    document.querySelectorAll("[data-page-key]").forEach((b) => b.addEventListener("click", () => {
      go("front", code, { ...query, [b.dataset.pageKey]: b.dataset.page });
    }));
  }

  async function viewUncontested(query) {
    if (!state.summary) await loadSummary();
    const d = await api("uncontested/", { type: state.type, district: query.district });
    const rows = d.results.map((w, i) => `
      <tr class="clickable-row" data-href="${href("ward", w.code)}">
        <td>${i + 1}</td>
        <th>${w.number}. ${txt(w.name)}</th>
        <td>${esc(w.district.name)}</td>
        <td>${esc(w.local_body.name)} <span class="muted" style="font-size:0.72rem">(${esc(w.local_body.type_label)})</span></td>
        <td>${txt(w.candidate)}</td>
        <td>${esc(w.party || "-")}</td>
        <td>${frontChip(w.front)}</td>
      </tr>`);
    const total = d.districts.reduce((a, x) => a + x.count, 0);
    $("content").innerHTML = `
      ${navButtons()}
      <div class="breadcrumb-filter-row">
        ${breadcrumb([{ label: "Uncontested Results" }])}
        <div class="inline-filters"><label class="filter-label" for="uc-district">District:</label>
          <select id="uc-district" class="filter-select">
            <option value="all">All Districts (${num(total)})</option>
            ${d.districts.map((x) => `<option value="${esc(x.code)}" ${query.district === x.code ? "selected" : ""}>${esc(x.name)} (${num(x.count)})</option>`).join("")}
          </select></div>
      </div>
      ${typeTabs()}
      ${table("UNCONTESTED CANDIDATES / SEATS", ["#", "Ward", "District", "Local Body", "Winning Candidate", "Party", "Front"], rows,
        { badge: `${num(rows.length)} Seats`, empty: "No uncontested seats." })}`;
    $("uc-district").addEventListener("change", (e) => go("uncontested", "", { district: e.target.value }));
  }

  async function viewSearch(query) {
    if (!state.summary) await loadSummary();
    const q = (query.q || "").trim();
    const d = q.length >= 2 ? await api("search/", { q }) : { local_bodies: [], wards: [] };
    const lbRows = d.local_bodies.map((l) => `
      <tr class="clickable-row" data-href="${href("lb", l.code)}"><th>${esc(l.name)}</th><td>${esc(l.type_label)}</td><td>${esc(l.district)}</td></tr>`);
    const wardRows = d.wards.map((w) => `
      <tr class="clickable-row" data-href="${href("ward", w.code)}">
        <th>${w.number}. ${txt(w.name)}</th><td>${esc(w.local_body.name)}</td><td>${esc(w.district.name)}</td>
        <td>${txt(w.candidate)}</td><td>${frontChip(w.front)}</td><td>${statusBadge(w.status)}</td>
      </tr>`);
    $("content").innerHTML = `
      ${navButtons()}
      ${breadcrumb([{ label: "Search" }])}
      <form class="search-box" data-search-form>
        <input class="filter-search-input" name="q" value="${esc(q)}" placeholder="Local body, ward or candidate name (English or Malayalam)" autofocus>
        <button type="submit">Search</button>
      </form>
      ${q.length < 2 ? '<div class="no-data"><p>Type at least 2 characters.</p></div>' : `
        ${table("LOCAL BODIES", ["Local Body", "Type", "District"], lbRows, { badge: lbRows.length, empty: "No local bodies found." })}
        ${table("WARDS", ["Ward", "Local Body", "District", "Winning / Leading Candidate", "Front", "Status"], wardRows, { badge: wardRows.length, empty: "No wards found." })}`}`;
  }

  // ---------------------------------------------------------------- render loop

  const VIEWS = {
    home: () => viewHome(),
    districts: () => viewDistricts(),
    district: (arg) => viewDistrict(arg),
    lb: (arg, q) => viewLocalBody(arg, q),
    ward: (arg) => viewWard(arg),
    front: (arg, q) => viewFront(arg, q),
    uncontested: (_a, q) => viewUncontested(q),
    search: (_a, q) => viewSearch(q),
  };

  async function render(opts = {}) {
    const token = ++state.renderToken;
    const { route, arg, query } = parseHash();
    const view = VIEWS[route] || VIEWS.home;
    const content = $("content");
    const scroll = window.scrollY;
    if (!opts.silent) content.innerHTML = spinner();
    try {
      // Views that do not load the summary themselves still need fresh header data.
      if (opts.silent && route !== "home" && route !== "districts") await loadSummary();
      await view(arg, query);
      if (token !== state.renderToken) return;
      renderHeader();
      renderFooter();
      if (opts.silent) window.scrollTo(0, scroll);
      else window.scrollTo(0, 0);
    } catch (err) {
      if (token !== state.renderToken) return;
      console.error(err);
      content.innerHTML = errorBox(err);
    }
  }

  // ---------------------------------------------------------------- events

  document.addEventListener("click", (e) => {
    const typeBtn = e.target.closest("[data-type]");
    if (typeBtn) {
      state.type = typeBtn.dataset.type;
      localStorage.setItem(TYPE_KEY, state.type);
      state.lbFilterDistrict = "all";
      const { route, arg, query } = parseHash();
      if (route === "front") go("front", arg, { q: query.q });
      else render();
      return;
    }
    const tabBtn = e.target.closest("[data-home-tab]");
    if (tabBtn) {
      state.homeTab = tabBtn.dataset.homeTab;
      renderHomeTables();
      return;
    }
    if (e.target.closest("[data-action=back]")) {
      if (history.length > 1) history.back(); else go("home");
      return;
    }
    // Rows and badges with data-href act as links, unless a real link sits inside them.
    const link = e.target.closest("[data-href]");
    const anchor = e.target.closest("a");
    if (link && (!anchor || anchor.contains(link))) {
      e.preventDefault();
      window.location.hash = link.dataset.href;
    }
  });

  document.addEventListener("submit", (e) => {
    const form = e.target.closest("[data-search-form]");
    if (!form) return;
    e.preventDefault();
    go("search", "", { q: (new FormData(form).get("q") || "").trim() });
  });

  window.addEventListener("hashchange", () => render());
  window.addEventListener("scroll", () => {
    $("scroll-to-top").classList.toggle("visible", window.scrollY > 400);
  });
  $("scroll-to-top").addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));

  renderHeader();
  renderFooter();
  render();
  startCountdown();
})();
