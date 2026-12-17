"use strict";
/* Ledgerly UI: register grid, review split view, monthly summary. No framework, no build. */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const inrPlain = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtMoney = (v) => (v === null || v === undefined || v === "" ? "" : inr.format(Number(v)));
const fmtPlain = (v) => (v === null || v === undefined || v === "" ? "" : inrPlain.format(Number(v)));
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const fmtDate = (iso) => {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  return `${d} ${MONTHS[Number(m) - 1]} ${y}`;
};
const fmtMonth = (ym) => {
  if (!ym || ym === "all") return "All months";
  if (ym === "undated") return "Undated";
  const [y, m] = ym.split("-");
  return `${MONTHS[Number(m) - 1]} ${y}`;
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const ICON = {
  pass: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m4.5 10.5 3.5 3.5 7.5-8"/></svg>',
  fail: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15"/></svg>',
  warn: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v7M10 15v.5"/></svg>',
  skip: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 10h10"/></svg>',
  x: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 6 8 8M14 6l-8 8"/></svg>',
};
const STATUS_TEXT = { ok: "Passed", review: "Review", fail: "Failed" };
const STATUS_ORDER = { fail: 0, review: 1, ok: 2 };
const SOURCE_TEXT = { rules: "Rules", llm: "LLM", user: "Edited", derived: "Derived", none: "" };

const state = {
  meta: null,
  invoices: [],
  filter: "all",
  month: "all",
  query: "",
  sort: { key: "status", dir: 1 },
  selected: null,
  current: null, // full invoice under review
  dirty: false,
  summaryMonth: null,
  loading: true,
  error: null,
};

/* Sizes go through the CSSOM because the CSP forbids inline style attributes. */
function paint(root) {
  $$("[data-w]", root).forEach((el) => {
    el.style.width = `${el.dataset.w}%`;
    if (el.dataset.l !== undefined) {
      el.style.left = `${el.dataset.l}%`;
      el.style.top = `${el.dataset.t}%`;
      el.style.height = `${el.dataset.h}%`;
    }
  });
}

/* ------------------------------------------------------------------ api */
async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { Accept: "application/json", ...(opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}) }, ...opts });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const j = await res.json(); if (j.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch (_) { /* keep status text */ }
    throw new Error(msg);
  }
  return res.json();
}

/* ------------------------------------------------------------------ toast + banner */
let toastTimer;
function toast(msg, isErr = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("err", isErr);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), isErr ? 6000 : 3200);
}
function banner(msg, retry) {
  const b = $("#banner");
  if (!msg) { b.hidden = true; b.textContent = ""; return; }
  b.innerHTML = `<strong>Something went wrong.</strong> <span>${esc(msg)}</span>`;
  if (retry) {
    const btn = document.createElement("button");
    btn.className = "btn btn-xs";
    btn.type = "button";
    btn.textContent = "Retry";
    btn.addEventListener("click", retry);
    b.appendChild(btn);
  }
  b.hidden = false;
}

/* ------------------------------------------------------------------ theme */
function applyTheme(choice) {
  const root = document.documentElement;
  if (choice === "light" || choice === "dark") root.setAttribute("data-theme", choice);
  else root.removeAttribute("data-theme");
  try { localStorage.setItem("ledgerly-theme", choice); } catch (_) { /* private mode */ }
  $$("[data-theme-choice]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.themeChoice === choice)));
}
function initTheme() {
  let choice = "system";
  try { choice = localStorage.getItem("ledgerly-theme") || "system"; } catch (_) { /* ignore */ }
  applyTheme(choice);
  const buttons = $$("[data-theme-choice]");
  buttons.forEach((b, i) => {
    b.addEventListener("click", () => applyTheme(b.dataset.themeChoice));
    b.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      const next = buttons[(i + (e.key === "ArrowRight" ? 1 : buttons.length - 1)) % buttons.length];
      next.focus();
      applyTheme(next.dataset.themeChoice);
    });
  });
}

/* ------------------------------------------------------------------ data */
async function loadInvoices() {
  state.loading = true;
  renderRegister();
  try {
    state.invoices = await api("/api/invoices");
    state.error = null;
    banner(null);
  } catch (e) {
    state.error = e.message;
    banner(`Could not load invoices: ${e.message}`, loadInvoices);
  }
  state.loading = false;
  fillMonths();
  renderRegister();
  renderStatus();
}

function monthsOf(list) {
  return [...new Set(list.map((i) => (i.invoice_date || "").slice(0, 7) || "undated"))].sort().reverse();
}
function fillMonths() {
  const months = monthsOf(state.invoices);
  const sel = $("#reg-month");
  sel.innerHTML = `<option value="all">All months</option>` + months.map((m) => `<option value="${m}">${fmtMonth(m)}</option>`).join("");
  sel.value = months.includes(state.month) ? state.month : "all";
  state.month = sel.value;
  const sum = $("#sum-month");
  sum.innerHTML = months.map((m) => `<option value="${m}">${fmtMonth(m)}</option>`).join("") + `<option value="all">All months</option>`;
  if (!state.summaryMonth || (!months.includes(state.summaryMonth) && state.summaryMonth !== "all")) state.summaryMonth = busiestMonth(months);
  sum.value = state.summaryMonth;
  updateExportLinks();
}
function busiestMonth(months) {
  let best = months[0] || "all";
  let n = -1;
  for (const m of months) {
    const c = state.invoices.filter((i) => (i.invoice_date || "").startsWith(m)).length;
    if (c > n) { n = c; best = m; }
  }
  return best;
}

function visibleInvoices() {
  const q = state.query.trim().toLowerCase();
  let list = state.invoices.filter((i) => {
    if (state.filter !== "all" && i.status !== state.filter) return false;
    if (state.month !== "all" && ((i.invoice_date || "").slice(0, 7) || "undated") !== state.month) return false;
    if (!q) return true;
    return [i.vendor_name, i.vendor_gstin, i.invoice_number, i.filename].some((v) => (v || "").toLowerCase().includes(q));
  });
  const { key, dir } = state.sort;
  list = list.slice().sort((a, b) => {
    let x = a[key], y = b[key];
    if (key === "status") { x = STATUS_ORDER[x]; y = STATUS_ORDER[y]; }
    if (x === y) return (a.invoice_date || "").localeCompare(b.invoice_date || "");
    if (x === null || x === undefined) return 1;
    if (y === null || y === undefined) return -1;
    return (typeof x === "number" ? x - y : String(x).localeCompare(String(y))) * dir;
  });
  return list;
}

/* ------------------------------------------------------------------ register */
function statusBadge(s) {
  const icon = s === "ok" ? ICON.pass : s === "fail" ? ICON.fail : ICON.warn;
  return `<span class="st st-${s}">${icon}${STATUS_TEXT[s]}</span>`;
}
function confCell(c) {
  const cls = c < 0.6 ? "conf-low" : c < 0.85 ? "conf-mid" : "";
  return `<span class="conf ${cls}"><span class="conf-bar"><i data-w="${Math.round(c * 100)}"></i></span>${c.toFixed(2)}</span>`;
}
function moneyCell(v) {
  if (!v) return `<td class="num zero">${v === 0 ? "–" : ""}</td>`;
  return `<td class="num">${fmtPlain(v)}</td>`;
}

function renderRegister() {
  const body = $("#register-body");
  const foot = $("#register-foot");
  const empty = $("#register-empty");
  const nomatch = $("#register-nomatch");
  const wrap = $("#register-wrap");
  $("#register").setAttribute("aria-busy", String(state.loading));
  if (state.loading && !state.invoices.length) {
    wrap.hidden = false; empty.hidden = true; nomatch.hidden = true;
    body.innerHTML = Array.from({ length: 8 }, () => `<tr class="skeleton">${"<td></td>".repeat(13)}</tr>`).join("");
    foot.innerHTML = "";
    return;
  }
  for (const k of ["all", "fail", "review", "ok"]) {
    const n = k === "all" ? state.invoices.length : state.invoices.filter((i) => i.status === k).length;
    $(`[data-count="${k}"]`).textContent = n;
  }
  if (!state.invoices.length) {
    wrap.hidden = true; nomatch.hidden = true; empty.hidden = !!state.error;
    return;
  }
  empty.hidden = true;
  const list = visibleInvoices();
  if (!list.length) { wrap.hidden = true; nomatch.hidden = false; return; }
  nomatch.hidden = true; wrap.hidden = false;
  body.innerHTML = list.map((i) => {
    const issues = i.issues.map((c) => `<span class="chip chip-${c.status}" title="${esc(c.label)}">${c.status === "fail" ? ICON.fail : ICON.warn}${esc(c.label)}</span>`).join("");
    return `<tr data-id="${esc(i.id)}" tabindex="-1" aria-selected="${i.id === state.selected}">
      <td>${statusBadge(i.status)}</td>
      <td class="vendor" title="${esc(i.filename)}">${esc(i.vendor_name || "—")}</td>
      <td class="mono-cell">${esc(i.vendor_gstin || "—")}</td>
      <td class="mono-cell">${esc(i.invoice_number || "—")}</td>
      <td>${fmtDate(i.invoice_date)}</td>
      <td>${esc(i.place_of_supply || "")}</td>
      ${moneyCell(i.taxable_value)}${moneyCell(i.cgst)}${moneyCell(i.sgst)}${moneyCell(i.igst)}
      <td class="num"><strong>${fmtPlain(i.total)}</strong></td>
      <td class="num">${confCell(i.confidence)}</td>
      <td><div class="chips-inline">${issues || '<span class="zero">None</span>'}</div></td>
    </tr>`;
  }).join("");
  const sum = (k) => list.reduce((a, i) => a + (Number(i[k]) || 0), 0);
  foot.innerHTML = `<tr><td colspan="6">${list.length} invoice${list.length === 1 ? "" : "s"} shown</td>
    <td class="num">${fmtPlain(sum("taxable_value"))}</td><td class="num">${fmtPlain(sum("cgst"))}</td>
    <td class="num">${fmtPlain(sum("sgst"))}</td><td class="num">${fmtPlain(sum("igst"))}</td>
    <td class="num">${fmtPlain(sum("total"))}</td><td></td><td></td></tr>`;
  $$("#register thead th").forEach((th) => {
    const b = th.querySelector("button");
    if (!b) return;
    if (b.dataset.sort === state.sort.key) th.setAttribute("aria-sort", state.sort.dir === 1 ? "ascending" : "descending");
    else th.removeAttribute("aria-sort");
  });
  paint(body);
  const rows = $$("#register-body tr");
  const sel = rows.find((r) => r.dataset.id === state.selected) || rows[0];
  if (sel) sel.tabIndex = 0;
}

function selectRow(tr, focus = true) {
  $$("#register-body tr").forEach((r) => { r.tabIndex = -1; r.setAttribute("aria-selected", "false"); });
  tr.tabIndex = 0;
  tr.setAttribute("aria-selected", "true");
  state.selected = tr.dataset.id;
  if (focus) tr.focus();
}

function initRegister() {
  const body = $("#register-body");
  body.addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (tr) { selectRow(tr, false); location.hash = `#/invoice/${tr.dataset.id}`; }
  });
  body.addEventListener("keydown", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (!tr) return;
    const rows = $$("#register-body tr");
    const i = rows.indexOf(tr);
    let next = null;
    if (e.key === "ArrowDown" || e.key === "j") next = rows[Math.min(i + 1, rows.length - 1)];
    else if (e.key === "ArrowUp" || e.key === "k") next = rows[Math.max(i - 1, 0)];
    else if (e.key === "Home") next = rows[0];
    else if (e.key === "End") next = rows[rows.length - 1];
    else if (e.key === "Enter") { e.preventDefault(); location.hash = `#/invoice/${tr.dataset.id}`; return; }
    if (next) { e.preventDefault(); selectRow(next); }
  });
  $$(".filter").forEach((b) => b.addEventListener("click", () => {
    state.filter = b.dataset.filter;
    $$(".filter").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    renderRegister();
  }));
  $("#reg-month").addEventListener("change", (e) => { state.month = e.target.value; updateExportLinks(); renderRegister(); });
  $$("#register thead [data-sort]").forEach((b) => b.addEventListener("click", () => {
    const key = b.dataset.sort;
    state.sort = { key, dir: state.sort.key === key ? -state.sort.dir : 1 };
    renderRegister();
  }));
  const search = $("#search");
  search.addEventListener("input", () => {
    state.query = search.value;
    if (currentView() !== "register") location.hash = "#/register";
    renderRegister();
  });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { search.value = ""; state.query = ""; renderRegister(); search.blur(); }
    if (e.key === "Enter" || e.key === "ArrowDown") {
      const first = $("#register-body tr");
      if (first) { e.preventDefault(); selectRow(first); }
    }
  });
  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-action]");
    if (!a) return;
    if (a.dataset.action === "upload") $("#file-input").click();
    if (a.dataset.action === "paste") openPaste();
    if (a.dataset.action === "clear-filters") {
      state.filter = "all"; state.month = "all"; state.query = ""; $("#search").value = ""; $("#reg-month").value = "all";
      $$(".filter").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.filter === "all")));
      renderRegister();
    }
  });
}

/* ------------------------------------------------------------------ status bar */
function renderStatus() {
  const all = state.invoices;
  if (state.error) { $("#sb-left").textContent = "Offline: could not reach the server."; return; }
  const n = (s) => all.filter((i) => i.status === s).length;
  const total = all.filter((i) => !i.duplicate_of).reduce((a, i) => a + (Number(i.total) || 0), 0);
  $("#sb-left").innerHTML = `<strong>${all.length}</strong> invoices · <span>${n("fail")} failed</span> · <span>${n("review")} to review</span> · <span>${n("ok")} passed</span>`;
  const llm = state.meta && state.meta.llm_configured ? "Optional LLM on" : "Rules only (offline)";
  $("#sb-right").textContent = `${state.meta && state.meta.demo ? "Demo data · " : ""}${llm} · Invoice value ${fmtMoney(total)}`;
}

/* ------------------------------------------------------------------ review */
const FIELD_KIND = {
  vendor_gstin: "mono", buyer_gstin: "mono", invoice_number: "mono",
  taxable_value: "money", round_off: "money", total: "money", invoice_date: "date", place_of_supply: "pos",
};

function displayValue(name, v) {
  if (v === null || v === undefined) return "";
  const kind = FIELD_KIND[name];
  if (kind === "money") return fmtPlain(v);
  if (kind === "date") { const [y, m, d] = String(v).split("-"); return `${d}/${m}/${y}`; }
  if (kind === "pos") { const name2 = state.meta && state.meta.states ? state.meta.states[v] : ""; return name2 ? `${v}-${name2}` : String(v); }
  return String(v);
}

async function openInvoice(id) {
  const reviewEl = $("#review");
  $("#review-empty").hidden = true;
  reviewEl.hidden = false;
  reviewEl.setAttribute("aria-busy", "true");
  if (!state.current || state.current.id !== id) $("#rv-fields").innerHTML = `<tr><td colspan="4" class="loading">Loading invoice…</td></tr>`;
  try {
    const inv = await api(`/api/invoices/${encodeURIComponent(id)}`);
    state.current = inv;
    state.selected = id;
    state.dirty = false;
    renderReview();
  } catch (e) {
    reviewEl.hidden = true;
    $("#review-empty").hidden = false;
    toast(`Could not open invoice: ${e.message}`, true);
  }
  reviewEl.setAttribute("aria-busy", "false");
}

function navList() { return visibleInvoices().map((i) => i.id); }

function renderReview() {
  const inv = state.current;
  if (!inv) return;
  const s = inv.summary;
  $("#rv-status").outerHTML = statusBadge(inv.status).replace('<span class="st', '<span id="rv-status" class="st');
  $("#h-review").textContent = `${s.vendor_name || "Unknown vendor"} · ${s.invoice_number || "no number"}`;
  $("#rv-file").textContent = inv.filename;
  const ids = navList();
  const pos = ids.indexOf(inv.id);
  $("#rv-pos").textContent = pos >= 0 ? `${pos + 1} of ${ids.length}` : "";
  $("#rv-prev").disabled = pos <= 0;
  $("#rv-next").disabled = pos < 0 || pos >= ids.length - 1;
  $("#rv-llm").hidden = !(state.meta && state.meta.llm_configured);

  // preview
  const img = $("#preview-img");
  const pageEl = $("#preview-page");
  const txt = $("#preview-text");
  if (inv.has_file) {
    pageEl.hidden = false; txt.hidden = true;
    img.alt = `First page of ${inv.filename}`;
    const src = `/api/invoices/${encodeURIComponent(inv.id)}/preview.png`;
    if (img.getAttribute("src") !== src) img.src = src;
    $("#rv-open").hidden = false;
    $("#rv-open").href = `/api/invoices/${encodeURIComponent(inv.id)}/file`;
  } else {
    pageEl.hidden = true; txt.hidden = false; txt.textContent = inv.text;
    $("#rv-open").hidden = true;
  }
  $("#preview-boxes").innerHTML = Object.entries(inv.boxes || {}).flatMap(([name, boxes]) =>
    boxes.filter((b) => b[0] === 0).map((b) => `<div data-box="${esc(name)}" data-l="${b[1] * 100}" data-t="${b[2] * 100}" data-w="${(b[3] - b[1]) * 100}" data-h="${(b[4] - b[2]) * 100}"></div>`)
  ).join("");

  // checks
  $("#rv-checks").innerHTML = inv.checks.map((c) =>
    `<span role="listitem" class="chip chip-${c.status}" title="${esc(c.reason)}">${ICON[c.status]}${esc(c.label)}<span class="sr-only">: ${c.status === "pass" ? "passed" : c.status === "skip" ? "not checked" : c.status === "warn" ? "warning" : "failed"}</span></span>`
  ).join("");
  const bad = inv.checks.filter((c) => c.status === "fail" || c.status === "warn");
  $("#rv-issues").innerHTML = bad.map((c) =>
    `<li class="i-${c.status}">${c.status === "fail" ? ICON.fail : ICON.warn}<strong>${esc(c.label)}</strong><span>${esc(c.reason)}</span></li>`
  ).join("");

  // fields
  const flagged = new Set(bad.filter((c) => c.status === "fail").flatMap((c) => c.fields));
  const labels = state.meta ? state.meta.fields : {};
  $("#rv-fields").innerHTML = Object.entries(labels).map(([name, label]) => {
    const f = inv.fields[name] || { value: null, score: 0, source: "none" };
    const kind = FIELD_KIND[name] || "";
    const has = f.value !== null && f.value !== "";
    const weak = has && f.score < 0.6;
    const ph = name === "invoice_date" ? "DD/MM/YYYY" : name === "place_of_supply" ? "e.g. 27 or Maharashtra" : "Not found";
    return `<tr data-field="${name}" class="${weak ? "weak" : ""} ${flagged.has(name) ? "flag" : ""}">
      <td class="label"><label for="f-${name}">${esc(label)}</label></td>
      <td><input id="f-${name}" class="cell-input ${kind === "money" ? "num" : ""} ${kind === "mono" ? "mono" : ""}" name="${name}" value="${esc(displayValue(name, f.value))}" data-orig="${esc(displayValue(name, f.value))}" placeholder="${ph}" ${kind === "money" ? 'inputmode="decimal"' : ""}></td>
      <td class="ro num">${has ? confCell(f.score) : '<span class="zero">–</span>'}</td>
      <td class="ro"><span class="src src-${f.source}">${SOURCE_TEXT[f.source] || ""}</span></td>
    </tr>`;
  }).join("");
  paint($("#preview-boxes"));
  paint($("#rv-fields"));
  renderItems();
  renderTaxes();
  $("#rv-notes").innerHTML = (inv.notes || []).map((n) => `<p>${esc(n)}</p>`).join("");
  setDirty(false);
}

function itemRow(li, i) {
  const n = (v) => (v === null || v === undefined ? "" : v);
  return `<tr data-i="${i}">
    <td><input class="cell-input" data-k="description" value="${esc(li.description)}" aria-label="Line ${i + 1} description"></td>
    <td><input class="cell-input mono" data-k="hsn" value="${esc(li.hsn)}" aria-label="Line ${i + 1} HSN or SAC" inputmode="numeric" size="8"></td>
    <td><input class="cell-input num" data-k="quantity" value="${esc(n(li.quantity))}" aria-label="Line ${i + 1} quantity" inputmode="decimal" size="5"></td>
    <td><input class="cell-input num" data-k="rate" value="${li.rate === null || li.rate === undefined ? "" : esc(fmtPlain(li.rate))}" aria-label="Line ${i + 1} rate" inputmode="decimal" size="9"></td>
    <td><input class="cell-input num" data-k="amount" value="${li.amount === null || li.amount === undefined ? "" : esc(fmtPlain(li.amount))}" aria-label="Line ${i + 1} amount" inputmode="decimal" size="10"></td>
    <td><input class="cell-input num" data-k="gst_rate" value="${esc(n(li.gst_rate))}" aria-label="Line ${i + 1} GST rate" inputmode="decimal" size="4"></td>
    <td><button type="button" class="rm" data-rm-item="${i}" aria-label="Remove line ${i + 1}">${ICON.x}</button></td>
  </tr>`;
}
function renderItems() {
  const items = state.current.line_items;
  $("#rv-items").innerHTML = items.length ? items.map(itemRow).join("") : `<tr><td colspan="7" class="ro zero">No line items found. Add them with “Add line”.</td></tr>`;
  const sum = items.reduce((a, li) => a + (Number(li.amount) || 0), 0);
  $("#rv-items-foot").innerHTML = `<tr><td colspan="4">Sum of lines</td><td class="num">${fmtPlain(sum)}</td><td colspan="2"></td></tr>`;
}
function taxRow(t, i) {
  const opts = ["CGST", "SGST", "IGST", "CESS"].map((k) => `<option${k === t.kind ? " selected" : ""}>${k}</option>`).join("");
  return `<tr data-i="${i}">
    <td><select class="cell-input" data-k="kind" aria-label="Tax ${i + 1} type">${opts}</select></td>
    <td><input class="cell-input num" data-k="rate" value="${t.rate === null || t.rate === undefined ? "" : esc(t.rate)}" aria-label="Tax ${i + 1} rate percent" inputmode="decimal"></td>
    <td><input class="cell-input num" data-k="amount" value="${esc(fmtPlain(t.amount))}" aria-label="Tax ${i + 1} amount" inputmode="decimal"></td>
    <td><button type="button" class="rm" data-rm-tax="${i}" aria-label="Remove tax line ${i + 1}">${ICON.x}</button></td>
  </tr>`;
}
function renderTaxes() {
  const t = state.current.tax_lines;
  $("#rv-taxes").innerHTML = t.length ? t.map(taxRow).join("") : `<tr><td colspan="4" class="ro zero">No tax lines found.</td></tr>`;
}

function num(v) {
  const s = String(v ?? "").replace(/[₹,\s]|rs\.?/gi, "");
  if (s === "") return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : NaN;
}

function readItems() {
  return $$("#rv-items tr[data-i]").map((tr) => {
    const g = (k) => tr.querySelector(`[data-k="${k}"]`).value;
    return { description: g("description").trim(), hsn: g("hsn").trim(), quantity: num(g("quantity")), rate: num(g("rate")), amount: num(g("amount")), gst_rate: num(g("gst_rate")) };
  });
}
function readTaxes() {
  return $$("#rv-taxes tr[data-i]").map((tr) => {
    const g = (k) => tr.querySelector(`[data-k="${k}"]`).value;
    return { kind: g("kind"), rate: num(g("rate")), amount: num(g("amount")) ?? 0 };
  });
}

function setDirty(d) {
  state.dirty = d;
  $("#rv-save").disabled = !d;
  $("#rv-revert").disabled = !d;
}

async function save() {
  if (!state.current || !state.dirty) return;
  const fields = {};
  $$("#rv-fields input").forEach((inp) => { if (inp.value !== inp.dataset.orig) fields[inp.name] = inp.value; });
  const patch = { fields };
  const items = readItems();
  const taxes = readTaxes();
  const badNum = [...items.flatMap((r) => [r.quantity, r.rate, r.amount, r.gst_rate]), ...taxes.flatMap((t) => [t.rate, t.amount])].some((v) => Number.isNaN(v));
  if (badNum) { toast("One of the numbers in the line items or tax lines is not a number.", true); return; }
  if (state.itemsTouched) patch.line_items = items;
  if (state.taxesTouched) patch.tax_lines = taxes;
  $("#rv-save").disabled = true;
  try {
    const inv = await api(`/api/invoices/${encodeURIComponent(state.current.id)}`, { method: "PATCH", body: JSON.stringify(patch) });
    state.current = inv;
    state.itemsTouched = state.taxesTouched = false;
    await refreshList();
    renderReview();
    const fails = inv.checks.filter((c) => c.status === "fail").length;
    toast(fails ? `Saved. ${fails} check${fails === 1 ? "" : "s"} still failing.` : "Saved. All checks pass or only warnings remain.");
  } catch (e) {
    $("#rv-save").disabled = false;
    toast(e.message, true);
  }
}

async function refreshList() {
  try { state.invoices = await api("/api/invoices"); } catch (e) { toast(e.message, true); }
  fillMonths();
  renderRegister();
  renderStatus();
}

function step(delta) {
  if (!state.current) return;
  if (state.dirty && !confirm("Discard unsaved corrections?")) return;
  const ids = navList();
  const i = ids.indexOf(state.current.id);
  const next = ids[i + delta];
  if (next) location.hash = `#/invoice/${next}`;
}

function initReview() {
  const form = $("#rv-form");
  form.addEventListener("input", (e) => {
    const t = e.target;
    if (t.closest("#rv-items")) state.itemsTouched = true;
    if (t.closest("#rv-taxes")) state.taxesTouched = true;
    if (t.classList.contains("cell-input")) t.classList.toggle("dirty", t.dataset.orig === undefined || t.value !== t.dataset.orig);
    setDirty(true);
  });
  form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
  form.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.matches("input")) { e.preventDefault(); save(); }
  });
  const boxFor = (name, on) => $$(`#preview-boxes [data-box="${CSS.escape(name)}"]`).forEach((b) => b.classList.toggle("on", on));
  const rowName = (e) => (e.target.closest("tr[data-field]") || {}).dataset?.field;
  form.addEventListener("focusin", (e) => { const n = rowName(e); if (n) boxFor(n, true); });
  form.addEventListener("focusout", (e) => { const n = rowName(e); if (n) boxFor(n, false); });
  form.addEventListener("mouseover", (e) => { const n = rowName(e); if (n) boxFor(n, true); });
  form.addEventListener("mouseout", (e) => { const n = rowName(e); if (n) boxFor(n, false); });
  form.addEventListener("click", (e) => {
    const ri = e.target.closest("[data-rm-item]");
    const rt = e.target.closest("[data-rm-tax]");
    if (ri) { state.current.line_items = readItems(); state.current.line_items.splice(Number(ri.dataset.rmItem), 1); state.itemsTouched = true; renderItems(); setDirty(true); }
    if (rt) { state.current.tax_lines = readTaxes(); state.current.tax_lines.splice(Number(rt.dataset.rmTax), 1); state.taxesTouched = true; renderTaxes(); setDirty(true); }
  });
  $("#add-item").addEventListener("click", () => {
    state.current.line_items = [...readItems(), { description: "", hsn: "", quantity: null, rate: null, amount: null, gst_rate: null }];
    state.itemsTouched = true; renderItems(); setDirty(true);
    const last = $$("#rv-items tr[data-i]").pop(); if (last) last.querySelector("input").focus();
  });
  $("#add-tax").addEventListener("click", () => {
    state.current.tax_lines = [...readTaxes(), { kind: "IGST", rate: null, amount: 0 }];
    state.taxesTouched = true; renderTaxes(); setDirty(true);
  });
  $("#rv-save").addEventListener("click", save);
  $("#rv-revert").addEventListener("click", () => { if (state.current) openInvoice(state.current.id); });
  $("#rv-prev").addEventListener("click", () => step(-1));
  $("#rv-next").addEventListener("click", () => step(1));
  $("#rv-delete").addEventListener("click", async () => {
    const inv = state.current;
    if (!inv || !confirm(`Remove ${inv.filename} from Ledgerly? The original file on your computer is not touched.`)) return;
    try {
      await api(`/api/invoices/${encodeURIComponent(inv.id)}`, { method: "DELETE" });
      state.current = null;
      await refreshList();
      toast(`Removed ${inv.filename}.`);
      location.hash = "#/register";
    } catch (e) { toast(e.message, true); }
  });
  $("#rv-llm").addEventListener("click", async () => {
    const inv = state.current;
    if (!inv) return;
    const b = $("#rv-llm");
    b.disabled = true; b.textContent = "Re-extracting…";
    try {
      state.current = await api(`/api/invoices/${encodeURIComponent(inv.id)}/reextract?llm=always`, { method: "POST" });
      await refreshList();
      renderReview();
      toast("Re-extracted. LLM values went through the same checks.");
    } catch (e) { toast(e.message, true); }
    b.disabled = false; b.textContent = "Re-extract with LLM";
  });
  const img = $("#preview-img");
  img.addEventListener("error", () => { if (img.getAttribute("src")) toast("Could not render the PDF preview.", true); });
}

/* ------------------------------------------------------------------ summary */
async function renderSummary() {
  const el = $("#summary-body");
  const month = state.summaryMonth || "all";
  updateExportLinks();
  if (!state.invoices.length && !state.loading) {
    el.innerHTML = `<div class="empty span-12"><h2>Nothing to summarise yet</h2><p>Upload invoices first; totals by vendor, tax rate and input tax credit appear here.</p></div>`;
    return;
  }
  el.setAttribute("aria-busy", "true");
  if (!el.children.length) el.innerHTML = `<div class="loading span-12">Calculating…</div>`;
  let s;
  try { s = await api(`/api/summary?month=${encodeURIComponent(month)}`); }
  catch (e) { el.innerHTML = `<div class="empty span-12"><h2>Could not load the summary</h2><p>${esc(e.message)}</p></div>`; el.setAttribute("aria-busy", "false"); return; }
  const t = s.totals;
  const maxV = Math.max(1, ...s.by_vendor.map((v) => v.total));
  el.innerHTML = `
    <dl class="statement" aria-label="Totals for ${fmtMonth(s.month)}">
      <div><dt>Invoices</dt><dd>${s.counted}<small> of ${s.invoices}</small></dd></div>
      <div><dt>Taxable value</dt><dd>${fmtMoney(t.taxable || 0)}</dd></div>
      <div><dt>GST charged</dt><dd>${fmtMoney(t.tax || 0)}</dd></div>
      <div><dt>Invoice value</dt><dd>${fmtMoney(t.total || 0)}</dd></div>
      <div class="hl"><dt>ITC eligible</dt><dd>${fmtMoney(s.itc.total)}</dd></div>
      <div><dt>ITC held back</dt><dd>${fmtMoney(s.itc_held_tax)}<small> · ${s.itc_held.length} inv.</small></dd></div>
    </dl>
    <div class="card span-7">
      <table class="grid">
        <caption>By vendor</caption>
        <thead><tr><th scope="col">Vendor</th><th scope="col">GSTIN</th><th scope="col" class="num">Inv.</th><th scope="col" class="num">Taxable</th><th scope="col" class="num">GST</th><th scope="col" class="num">Total</th><th scope="col" class="num">Share</th></tr></thead>
        <tbody>${s.by_vendor.map((v) => `<tr><td>${esc(v.vendor_name)}</td><td class="mono-cell">${esc(v.vendor_gstin)}</td><td class="num">${v.invoices}</td><td class="num">${fmtPlain(v.taxable)}</td><td class="num">${fmtPlain(v.tax)}</td><td class="num">${fmtPlain(v.total)}</td><td class="num"><span class="share"><span class="share-track"><i data-w="${(v.total / maxV * 100).toFixed(1)}"></i></span>${t.total ? Math.round(v.total / t.total * 100) : 0}%</span></td></tr>`).join("")}
          <tr class="total"><td colspan="2">Total</td><td class="num">${s.counted}</td><td class="num">${fmtPlain(t.taxable || 0)}</td><td class="num">${fmtPlain(t.tax || 0)}</td><td class="num">${fmtPlain(t.total || 0)}</td><td></td></tr>
        </tbody>
      </table>
    </div>
    <div class="card span-5">
      <table class="grid">
        <caption>By GST rate</caption>
        <thead><tr><th scope="col" class="num">Rate</th><th scope="col" class="num">Taxable</th><th scope="col" class="num">IGST</th><th scope="col" class="num">CGST</th><th scope="col" class="num">SGST</th></tr></thead>
        <tbody>${s.by_rate.map((r) => `<tr><td class="num">${r.rate}%</td><td class="num">${fmtPlain(r.taxable)}</td><td class="num">${fmtPlain(r.igst)}</td><td class="num">${fmtPlain(r.cgst)}</td><td class="num">${fmtPlain(r.sgst)}</td></tr>`).join("")}</tbody>
      </table>
      <table class="grid">
        <caption>Input tax credit</caption>
        <thead><tr><th scope="col">Head</th><th scope="col" class="num">Eligible</th></tr></thead>
        <tbody>
          <tr><td>Integrated tax (IGST)</td><td class="num">${fmtPlain(s.itc.igst)}</td></tr>
          <tr><td>Central tax (CGST)</td><td class="num">${fmtPlain(s.itc.cgst)}</td></tr>
          <tr><td>State/UT tax (SGST)</td><td class="num">${fmtPlain(s.itc.sgst)}</td></tr>
          <tr class="total"><td>Total eligible</td><td class="num itc-ok">${fmtPlain(s.itc.total)}</td></tr>
        </tbody>
      </table>
    </div>
    <div class="card span-12">
      <table class="grid">
        <caption>Credit held back (${s.itc_held.length})</caption>
        <thead><tr><th scope="col">Vendor</th><th scope="col">Invoice no.</th><th scope="col" class="num">GST</th><th scope="col">Why</th></tr></thead>
        <tbody>${s.itc_held.length ? s.itc_held.map((h) => `<tr><td><a href="#/invoice/${esc(h.id)}">${esc(h.vendor_name)}</a></td><td class="mono-cell">${esc(h.invoice_number)}</td><td class="num itc-held">${fmtPlain(h.tax)}</td><td>${esc(h.reason)}</td></tr>`).join("") : `<tr><td colspan="4" class="zero">Nothing held back this month.</td></tr>`}</tbody>
      </table>
    </div>`;
  paint(el);
  el.setAttribute("aria-busy", "false");
}

/* ------------------------------------------------------------------ uploads, paste, export */
async function uploadFiles(files) {
  const list = Array.from(files).filter((f) => /\.(pdf|txt)$/i.test(f.name) || f.type === "application/pdf");
  if (!list.length) { toast("Choose PDF or .txt files.", true); return; }
  const fd = new FormData();
  list.forEach((f) => fd.append("files", f));
  toast(`Extracting ${list.length} file${list.length === 1 ? "" : "s"}…`);
  try {
    const r = await api("/api/invoices/upload", { method: "POST", body: fd });
    await refreshList();
    const msg = `Added ${r.added.length} invoice${r.added.length === 1 ? "" : "s"}.` + (r.errors.length ? ` ${r.errors.length} skipped: ${r.errors.map((e) => `${e.file}: ${e.error}`).join(" ")}` : "");
    toast(msg, r.errors.length > 0);
    if (r.added.length === 1) location.hash = `#/invoice/${r.added[0]}`;
  } catch (e) { toast(`Upload failed: ${e.message}`, true); }
}

function openPaste() {
  const d = $("#paste-dialog");
  if (!d.open) d.showModal();
  $("#paste-text").focus();
}

function initIO() {
  $("#btn-upload").addEventListener("click", () => $("#file-input").click());
  $("#file-input").addEventListener("change", (e) => { uploadFiles(e.target.files); e.target.value = ""; });
  $("#btn-paste").addEventListener("click", openPaste);
  $("#paste-cancel").addEventListener("click", () => $("#paste-dialog").close());
  $("#paste-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = $("#paste-text").value;
    if (!text.trim()) { toast("Paste the invoice text first.", true); return; }
    try {
      const inv = await api("/api/invoices/text", { method: "POST", body: JSON.stringify({ text, filename: $("#paste-name").value.trim() || "pasted.txt" }) });
      $("#paste-dialog").close();
      $("#paste-text").value = "";
      await refreshList();
      location.hash = `#/invoice/${inv.id}`;
    } catch (err) { toast(err.message, true); }
  });
  // drag and drop
  let depth = 0;
  window.addEventListener("dragenter", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) { depth++; $("#dropzone").hidden = false; } });
  window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) $("#dropzone").hidden = true; });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => { e.preventDefault(); depth = 0; $("#dropzone").hidden = true; if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files); });
  // export menu
  const btn = $("#btn-export");
  const menu = $("#export-list");
  const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  btn.addEventListener("click", () => {
    const open = menu.hidden;
    menu.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    if (open) menu.querySelector("a").focus();
  });
  menu.addEventListener("keydown", (e) => {
    const items = $$("a", menu);
    const i = items.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
    if (e.key === "Escape") { close(); btn.focus(); }
  });
  menu.addEventListener("click", close);
  document.addEventListener("click", (e) => { if (!e.target.closest("#export-menu")) close(); });
}

function exportMonth() {
  if (currentView() === "summary") return state.summaryMonth || "all";
  return state.month || "all";
}
function updateExportLinks() {
  const m = encodeURIComponent(exportMonth());
  $("#exp-xlsx").href = `/api/export/ledgerly.xlsx?month=${m}`;
  $("#exp-b2b").href = `/api/export/b2b.csv?month=${m}`;
  $("#exp-sum").href = `/api/export/summary.csv?month=${m}`;
}

/* ------------------------------------------------------------------ routing + keys */
function currentView() {
  const h = location.hash || "#/register";
  if (h.startsWith("#/invoice/") || h.startsWith("#/review")) return "review";
  if (h.startsWith("#/summary")) return "summary";
  return "register";
}

async function route() {
  const view = currentView();
  $$(".view").forEach((v) => { v.hidden = v.id !== `view-${view}`; });
  $$(".views a").forEach((a) => { if (a.dataset.view === view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  updateExportLinks();
  if (view === "review") {
    const m = location.hash.match(/^#\/invoice\/([^/?]+)/);
    let id = m ? decodeURIComponent(m[1]) : state.selected;
    if (!id) {
      const first = visibleInvoices()[0];
      id = first && first.id;
    }
    if (id) {
      await openInvoice(id);
      const field = (location.hash.match(/[?&]field=([a-z_]+)/) || [])[1];
      const input = field && document.getElementById(`f-${field}`);
      if (input) input.focus();
    }
    else { $("#review").hidden = true; $("#review-empty").hidden = false; }
    document.title = state.current ? `${state.current.summary.vendor_name || "Invoice"} · Ledgerly` : "Review · Ledgerly";
  } else if (view === "summary") {
    document.title = "Monthly summary · Ledgerly";
    renderSummary();
  } else {
    document.title = "Ledgerly · GST invoice extraction";
    renderRegister();
    const sel = $$("#register-body tr").find((r) => r.dataset.id === state.selected);
    if (sel) { selectRow(sel, document.activeElement === document.body); sel.scrollIntoView({ block: "nearest" }); }
  }
}

function typing(e) {
  const t = e.target;
  return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
}

function initKeys() {
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && currentView() === "review") { e.preventDefault(); save(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey || typing(e) || document.querySelector("dialog[open]")) return;
    const k = e.key;
    if (k === "/") { e.preventDefault(); $("#search").focus(); $("#search").select(); }
    else if (k === "1") location.hash = "#/register";
    else if (k === "2") location.hash = state.selected ? `#/invoice/${state.selected}` : "#/review";
    else if (k === "3") location.hash = "#/summary";
    else if (k === "u" || k === "U") $("#file-input").click();
    else if (k === "p" || k === "P") { e.preventDefault(); openPaste(); }
    else if (k === "e" || k === "E") $("#btn-export").click();
    else if (k === "?") $("#keys-dialog").showModal();
    else if (currentView() === "review" && (k === "j" || k === "J")) step(1);
    else if (currentView() === "review" && (k === "k" || k === "K")) step(-1);
    else if (k === "Escape" && currentView() === "review") {
      if (state.dirty && !confirm("Discard unsaved corrections?")) return;
      location.hash = "#/register";
    }
  });
  window.addEventListener("beforeunload", (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = ""; } });
}

async function init() {
  initTheme();
  initRegister();
  initReview();
  initIO();
  initKeys();
  $("#sum-month").addEventListener("change", (e) => { state.summaryMonth = e.target.value; renderSummary(); });
  try {
    state.meta = await api("/api/meta");
  } catch (e) {
    banner(`Could not reach the Ledgerly server: ${e.message}`, () => location.reload());
  }
  await loadInvoices();
  window.addEventListener("hashchange", route);
  await route();
}

init();
