"use strict";
/* DialysisLifeline screen. Plain JavaScript, no libraries, no network except
   the local Python server. All text from the server is inserted with
   textContent (via h()), never innerHTML, so data cannot run as code. */

const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";

let state = null;        // the last /api/state answer
let selected = null;     // patient whose routes are drawn
let editing = null;      // patient ID shown in the dialog (null = adding)
let me = null;           // who is logged in: {authenticated, live, user, role, permissions}
let view = "overview";   // which section is shown
let planFilter = "all", planQuery = "", planSort = "attention";
let roadQuery = "";
let showAllMapRoads = false;   // map: direct village->centre roads only by default
let centreCity = "all";        // centres page city filter (curated cities)
let roadsAll = false;          // roads page: selected city only unless advanced
let lastOk = 0;          // when the screen last got fresh data from the program
let offline = false;     // the last background refresh failed

/** Browser storage is only a convenience (theme, user name); it may be blocked, so never rely on it. */
const store = {
  get(key) { try { return window.localStorage.getItem(key); } catch (e) { return null; } },
  set(key, value) { try { window.localStorage.setItem(key, value); } catch (e) { /* ignore */ } },
};

/** May the current user do this? (The server checks again; this only hides buttons.) */
const can = (permission) => !me || !me.live || (me.permissions || []).includes(permission);

const LABEL = { approved: "Approved", suggested: "Suggested", unplaced: "Not placed",
                approval_invalid: "Review needed" };
const ICON = { approved: "✓", suggested: "●", unplaced: "✕", approval_invalid: "!" };

/* ---------------------------------------------------------- helpers ---- */

/** Build an element. Children are text or nodes; null/false are skipped. */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

function svg(tag, attrs, parent, text) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) el.setAttribute(key, value);
  if (text !== undefined) el.textContent = text;
  if (parent) parent.append(el);
  return el;
}

const pad = (n) => String(n).padStart(2, "0");
const hourLabel = (hour) => `${hour < 24 ? "Today" : "Tomorrow"} ${pad(hour % 24)}:00`;
const mins = (n) => `${Math.round(n)} min`;
const arrow = (path) => path.join(" → ");
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function when(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

function badge(status) {
  return h("span", { class: `badge ${status}` }, `${ICON[status]} ${LABEL[status]}`);
}

let toastTimer = null;
function toast(message) {
  $("toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").textContent = ""; }, 6000);
}

function showError(message) {
  const box = $("errors");
  box.textContent = message;
  box.hidden = !message;
}

/* -------------------------------------------------------------- API ---- */

class ApiError extends Error {
  constructor(message, fields, status) {
    super(message);
    this.fields = fields || {};
    this.status = status;
  }
}

async function api(method, url, body, background = false) {
  let res;
  try {
    res = await fetch(url, {
      method,
      // X-Background: an automatic refresh is not user activity (it must not keep a log-in alive)
      headers: Object.assign(body === undefined ? {} : { "Content-Type": "application/json" },
                             background ? { "X-Background": "1" } : {}),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    throw new ApiError("Cannot reach the local program. Check that app.py is still running in the terminal window.", {}, 0);
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (res.status === 401 && data && data.login_required) {
    showLogin("Your session ended. Please log in again.");
  }
  if (!res.ok) {
    throw new ApiError((data && data.error) || `The program answered with an error (${res.status}).`,
                       data && data.fields, res.status);
  }
  return data;
}

/** Run an API call with a busy state, show errors, and re-render on success. */
async function act(call) {
  document.body.setAttribute("aria-busy", "true");
  showError("");
  try {
    const data = await call();
    if (data && data.state) { state = data.state; render(); }
    if (data && data.message) toast(data.message);
    return data;
  } catch (err) {
    showError(err.message);
    if (err.status === 409) await refresh();      // the plan on screen was out of date
    return null;
  } finally {
    document.body.removeAttribute("aria-busy");
  }
}

let refreshing = false;
async function refresh(background = false) {
  if (refreshing) return;
  refreshing = true;
  try {
    const fresh = await api("GET", "/api/state", undefined, background);
    state = fresh;
    lastOk = Date.now();
    setOffline(false);
    if (!background) showError("");
    if (!anyDialogOpen()) render(); else renderFresh();
  } catch (err) {
    if (err.status === 401) return;               // the log-in screen is already showing
    if (state) { setOffline(true); }              // keep showing the last data, say so clearly
    else { showError(err.message); $("mode").textContent = "Not connected"; }
  } finally {
    refreshing = false;
  }
}

const anyDialogOpen = () => Boolean(document.querySelector("dialog[open]"));

function setOffline(value) {
  offline = value;
  const box = $("offline");
  box.hidden = !value;
  if (value) {
    box.textContent = `Cannot reach the planner program. The screen shows data from ${new Date(lastOk).toLocaleTimeString()} and may be out of date. Trying again every 30 seconds. Check that app.py is still running.`;
  }
  renderFresh();
}

/** Re-read the plan every 30 s while the page is visible, so the screen never goes quietly stale. */
setInterval(() => {
  if (state && !document.hidden && !$("app").hidden) refresh(true);
}, 30000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && state && !$("app").hidden) refresh(true);
});
setInterval(() => { if (state) renderFresh(); }, 15000);

function ago(ms) {
  const m = Math.floor(ms / 60000);
  return m < 1 ? "just now" : m === 1 ? "1 minute ago" : `${m} minutes ago`;
}

function renderFresh() {
  const el = $("fresh-label");
  if (!el) return;
  el.textContent = lastOk ? `Updated ${new Date(lastOk).toLocaleTimeString()} (${ago(Date.now() - lastOk)})` : "";
  el.classList.toggle("bad-text", offline);
}

/* ------------------------------------------- navigation and theme ---- */

const VIEWS = ["overview", "map", "patients", "centres", "roads", "insights", "about"];
const viewStack = [];

function showView(name, focus, isBack = false) {
  if (!VIEWS.includes(name)) name = "overview";
  if (!isBack && view && view !== name) viewStack.push(view);
  view = name;
  document.querySelectorAll(".view").forEach((el) => { el.hidden = el.dataset.view !== name; });
  document.querySelectorAll("#nav a").forEach((a) => {
    if (a.dataset.view === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  if (location.hash !== `#${name}`) history.replaceState(null, "", `#${name}`);
  hidePop(); hideTip();
  if (focus) { const el = $(`view-${name}`); el.focus({ preventScroll: true }); window.scrollTo({ top: 0 }); }
}
window.addEventListener("hashchange", () => {
  const name = location.hash.slice(1);
  if (VIEWS.includes(name) && name !== view) showView(name, true);
});
document.querySelector(".brand").addEventListener("click", (e) => { e.preventDefault(); showView("overview", true); });
document.querySelectorAll("#nav a").forEach((a) => a.addEventListener("click", (e) => {
  e.preventDefault(); showView(a.dataset.view, true);
}));
/* Back button on every non-overview page: previous page, else Overview. */
document.querySelectorAll("[data-back]").forEach((b) => b.addEventListener("click", () => {
  showView(viewStack.pop() || "overview", true, true);
}));

function renderNav() {
  const n = state ? state.patients.filter(NEEDS).length : 0;
  const link = document.querySelector('#nav a[data-view="patients"]');
  let dot = link.querySelector(".nav-badge");
  if (n && !dot) { dot = h("span", { class: "nav-badge" }); link.append(dot); }
  if (dot) { if (n) { dot.textContent = n; dot.setAttribute("aria-label", `${n} need attention`); } else dot.remove(); }
  document.title = `${n ? `(${n}) ` : ""}DialysisLifeline`;
}

const THEMES = ["auto", "light", "dark"];
function applyTheme(t) {
  if (t === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", t);
  const b = $("theme");
  b.setAttribute("aria-label", `Colour theme: ${t === "auto" ? "automatic" : t}. Press to change.`);
  b.title = `Theme: ${t}`;
}
applyTheme(THEMES.includes(store.get("theme")) ? store.get("theme") : "auto");
$("theme").addEventListener("click", () => {
  const cur = THEMES.includes(store.get("theme")) ? store.get("theme") : "auto";
  const next = THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length];
  store.set("theme", next); applyTheme(next); toast(`Theme: ${next}`);
});

/* -------------------------------------------------- confirm dialog ---- */

/** Ask before doing something serious. Resolves true/false. `typed` = word the user must type. */
function ask({ title, message, items, confirmText = "Confirm", typed, danger = false }) {
  return new Promise((resolve) => {
    const dlg = $("confirm-dialog");
    $("cf-title").textContent = title;
    $("cf-msg").textContent = message || "";
    const list = $("cf-items");
    list.hidden = !(items && items.length);
    list.replaceChildren(...(items || []).map((t) => h("li", {}, t)));
    $("cf-typed").hidden = !typed;
    $("cf-input").value = "";
    if (typed) $("cf-label").textContent = `Type ${typed} to continue`;
    const ok = $("cf-ok");
    ok.textContent = confirmText;
    ok.className = `btn ${danger ? "danger" : "primary"}`;
    ok.disabled = Boolean(typed);
    let result = false;
    const onInput = () => { ok.disabled = $("cf-input").value.trim() !== typed; };
    const onSubmit = (e) => { e.preventDefault(); if (!ok.disabled) { result = true; dlg.close(); } };
    const onCancel = () => dlg.close();
    const onClose = () => {
      $("cf-input").removeEventListener("input", onInput);
      $("confirm-form").removeEventListener("submit", onSubmit);
      $("cf-cancel").removeEventListener("click", onCancel);
      dlg.removeEventListener("close", onClose);
      resolve(result);
    };
    $("cf-input").addEventListener("input", onInput);
    $("confirm-form").addEventListener("submit", onSubmit);
    $("cf-cancel").addEventListener("click", onCancel);
    dlg.addEventListener("close", onClose);
    dlg.showModal();
    (typed ? $("cf-input") : $("cf-cancel")).focus();     // the safe choice has focus by default
  });
}

/* ------------------------------------------------------- help ---- */

function openHelp() {
  const sec = (title, ...kids) => h("section", {}, h("h3", {}, title), ...kids);
  $("help-body").replaceChildren(
    sec("What this program does",
      h("p", {}, "It suggests which dialysis centre, machine and session time each patient should use during a flood, and checks that the road to the centre and the road home are both usable. Staff approve every plan and tell patients by phone.")),
    sec("Daily follow-up in a flood", h("p", {},
      "Most dialysis patients are prescribed treatment 2–3 times a week, not every day. But during a flood staff follow up every patient every day, because a missed or late session can become dangerous and roads can close within hours. The Overview page answers the 5 flood-morning questions in order:"), h("ol", {},
      h("li", {}, "Who must be treated? Patients due today, plus tomorrow's patients a doctor approved to come early before roads worsen."),
      h("li", {}, "Which roads can we trust right now? Only fresh “open” reports. Blocked, unknown or old roads are never used."),
      h("li", {}, "What is the safe plan? Centre, machine, session time and a safe route there and back for each patient."),
      h("li", {}, "Who do we call / help first? The Act now list: patients with no safe slot (referral, relocation or ambulance), then follow-up calls."),
      h("li", {}, "Approve, print, phone patients. Nothing is final until staff approve; paper is the fallback.")),
      h("p", {}, "New here? Press “Start 2-minute demo” on the Overview page for a guided walkthrough.")),
    sec("Symbols", h("ul", {},
      h("li", {}, "✓ Approved by staff   ● Suggested only   ✕ Not placed   ! Approval no longer safe"),
      h("li", {}, "On the city diagram (Map tab, one city at a time): villages on the left, centres on the right, only direct roads drawn — green CLEAR, red BLOCKED, amber UNKNOWN/TOO OLD. The patient list only shows that city's patients, and the Tell the patient card says where to go, when to leave and which road to avoid. Sahiwal, Pakpattan, Kamalia and Dadu (Sindh, the most vulnerable city case) have full diagrams; other towns are referral only."),
      h("li", {}, "Blue line = outward route, orange line = return route."))),
    sec("Feed your city data", h("ol", {},
      h("li", {}, "Patients page: patient code, home area/village, address/landmark, phone, schedule — form or Patient Excel/CSV template."),
      h("li", {}, "Centres page: centre name, area, machines/groups, power/water — form or Centre Excel/CSV template."),
      h("li", {}, "Roads page: road gatherers fill the plain Excel template and send it by USB/WhatsApp/e-mail; import it offline."))),
    sec("Why no Sync online button?", h("p", {},
      "In a flood there may be no internet, and patient data should not need a server or account. Sharing Excel/CSV files by USB, WhatsApp or e-mail is the sync — it works offline and nothing leaves this computer unless staff send a file.")),
    sec("Your role", h("p", {}, state && state.live && me
      ? `You are logged in as ${me.user} (${me.role}). Permissions: ${(me.permissions || []).join(", ") || "view only"}.`
      : "Demo mode: no login, everything is allowed and all data is fictional.")),
    sec("Keyboard", h("ul", {},
      h("li", {}, "Tab / Shift+Tab move between controls; Enter or Space presses a button or opens a road or place on the map."),
      h("li", {}, "Esc closes a dialog or map popup. Ctrl + scroll zooms the map."))),
    sec("Limits you should know", h("p", {},
      "The automatic check confirms the plan follows the safety rules using the road reports it has. It cannot know whether a report is true. Reports older than the limit are ignored, so keep them fresh. This tool is not clinically validated.")));
  $("help-dialog").showModal();
}
$("help-btn").addEventListener("click", openHelp);
$("help-close").addEventListener("click", () => $("help-dialog").close());

/* ----------------------------------- plan check and first steps ---- */

function renderCheck() {
  const v = state.verification, box = $("check");
  const trustedAges = state.roads.filter((r) => r.trusted && r.reported_at).map((r) => r.hours_old);
  const oldest = trustedAges.length ? Math.max(...trustedAges) : null;
  const refreshBtn = h("button", { type: "button", class: "btn small", onclick: () => refresh() }, "Refresh now");
  const fresh = h("span", { class: "fresh" }, h("span", { id: "fresh-label" }), refreshBtn);
  box.className = `check ${v.ok ? "ok" : "bad"}`;
  box.replaceChildren(
    h("strong", {}, v.ok ? "✓ Plan check passed" : "✕ Plan check FAILED"),
    h("span", { class: "grow" }, v.ok && v.checked === 0 ? "No placements to check yet."
      : v.ok
      ? `${plural(v.checked, "placement")} re-checked independently against ${v.rules} safety rules.${oldest !== null ? ` Oldest trusted road report: ${oldest} h (limit ${state.max_report_age} h).` : ""}`
      : "Do not approve. The independent check found problems:"),
    fresh,
    ...(v.ok ? [] : [h("ul", {}, v.violations.map((x) => h("li", {}, `${x.patient || "Plan"}: ${x.message}`)))]));
  renderFresh();
}

function renderCredibility() {
  const c = state.credibility, box = $("credibility-body");
  if (!c || !box) return;
  const f = c.data_freshness, v = c.verification;
  box.replaceChildren(h("ul", { class: "cred-list" },
    h("li", {}, h("strong", {}, "Independent check: "),
      v.ok ? `passed — ${plural(v.checked, "placement")} re-checked against ${v.rules} safety rules.`
           : "FAILED — do not approve until fixed."),
    h("li", {}, h("strong", {}, "Road evidence: "),
      `${f.trusted_roads} of ${f.total_roads} roads trusted; oldest trusted report `
      + `${f.oldest_trusted_report_hours === null ? "—" : f.oldest_trusted_report_hours + " h"} `
      + `(limit ${f.report_age_limit_hours} h); ${f.stale_or_unknown_refused} stale/unknown/blocked refused, not guessed.`),
    h("li", {}, h("strong", {}, "Objective: "), c.objective),
    h("li", {}, h("strong", {}, "Method: "), `${c.method}. ${c.deterministic}`),
    h("li", {}, h("strong", {}, "Predictions: "), c.predictions),
    h("li", {}, h("strong", {}, "Guarantee: "), c.guarantee)));
}

function renderFirstRun() {
  const box = $("firstrun");
  const fresh = state.live && me && !store.get("firstrun-hidden");
  const steps = [
    ["Record the road reports you have (Roads page). Roads start as “unknown” and are not used until reported open.", state.summary.roads_trusted > 0],
    ["Check each centre's power, water and machines (Centres page).", store.get("centres-seen") === "1"],
    ["Add patients by code (Patients page).", state.patients.length > 0],
    ["Read the suggestions and the “Needs attention” list.", state.patients.length > 0 && state.summary.approved + state.summary.unplaced > 0],
    ["Approve the plan, then phone each patient.", state.summary.approved > 0],
  ];
  const done = steps.every((s) => s[1]);
  box.hidden = !(fresh && !done);
  if (box.hidden) return;
  $("firstrun-list").replaceChildren(...steps.map(([t, ok]) => h("li", { class: ok ? "done" : "" }, h("span", {}, t))));
}

/** Who needs a human action first: no safe slot, then follow-up calls. */
function actNowList() {
  const rank = (p) => p.status === "approval_invalid" ? 0 : p.status === "unplaced" ? 1 : 2;
  return state.patients
    .filter((p) => NEEDS(p) || p.call === "Yes")
    .sort((a, b) => rank(a) - rank(b) || a.due_day - b.due_day
      || (a.phone === "no" ? 0 : 1) - (b.phone === "no" ? 0 : 1) || a.id.localeCompare(b.id));
}

const dueLabel = (p) => p.due_day === 0 ? "due today" : "due tomorrow";

/** The 5 flood-morning questions on Overview, using only existing pages/actions. */
function renderWorkflow() {
  const s = state.summary;
  const dueToday = state.patients.filter((p) => p.due_day === 0);
  const dueTomorrow = state.patients.filter((p) => p.due_day === 1);
  const early = dueTomorrow.filter((p) => p.early_ok);
  const act = actNowList();
  const bad = state.patients.filter(NEEDS);
  const first = $("attention-first");
  if (!state.verification.ok) {
    first.className = "attention-first urgent";
    first.textContent = "Act first: the independent plan check FAILED. Do not approve anything until the problem below is fixed.";
  } else if (bad.length) {
    first.className = "attention-first urgent";
    first.textContent = `Act first: ${bad.map((p) => p.id).join(", ")} ${bad.length === 1 ? "has" : "have"} no safe slot. `
      + "See the Act now list below and arrange referral, relocation or an ambulance transfer today. "
      + `${s.placed} of ${plural(s.total, "patient")} ${s.placed === 1 ? "has" : "have"} a safe suggested plan.`;
  } else if (s.suggested > 0) {
    first.className = "attention-first";
    first.textContent = `Act first: review and approve ${plural(s.suggested, "suggestion")}, then phone each patient.`
      + (act.length ? ` ${plural(act.length, "patient")} also need${act.length === 1 ? "s" : ""} a follow-up call today.` : "");
  } else if (s.total > 0) {
    first.className = "attention-first done";
    first.textContent = "All placements are approved. Print the plan, phone each patient, and follow up again tomorrow.";
  } else {
    first.className = "attention-first";
    first.textContent = "Start here: record road reports, check centre status, then add patient codes with their due day.";
  }
  $("wf-due-desc").textContent = s.total === 0
    ? "No patients yet. Add patient codes with their due day on the Patients page."
    : `${plural(dueToday.length, "patient")} due today; ${plural(dueTomorrow.length, "patient")} due tomorrow`
      + (early.length ? `, of whom ${early.length} ${early.length === 1 ? "has" : "have"} doctor approval to come early before roads worsen.` : ".");
  const untrusted = s.roads_total - s.roads_trusted;
  $("wf-roads-desc").textContent =
    `${s.roads_trusted} of ${s.roads_total} roads are trusted (fresh “open” report, at most ${state.max_report_age} h old).`
    + (untrusted ? ` ${plural(untrusted, "road")} ${untrusted === 1 ? "is" : "are"} blocked, unknown or too old and will not be used.` : " Every road is trusted.");
  $("wf-plan-desc").textContent = s.total === 0
    ? "The safe plan appears here once patients and road reports are entered."
    : `${s.placed} of ${plural(s.total, "patient")} placed: centre, machine, session time and a safe route there and back. `
      + "Open a patient to see why the suggestion is safe, or why no safe slot exists.";
  $("wf-act-desc").textContent = act.length === 0
    ? "Nobody is waiting for help or a follow-up call right now."
    : `${plural(act.length, "patient")} on the Act now list below, in call order`
      + (bad.length ? `, starting with ${bad[0].id} who has no safe slot.` : ".");
  $("wf-share-desc").textContent = s.suggested > 0
    ? `${plural(s.suggested, "suggestion")} waiting. Approving is a staff decision — the program never approves by itself.`
    : s.approved > 0 ? `${plural(s.approved, "placement")} approved by staff. Print/export, then phone each patient.`
    : "Approve placements first, then print/export the plan as a paper fallback.";
  const done = [s.total > 0, s.roads_trusted > 0, s.placed > 0, act.length === 0,
                s.suggested === 0 && s.approved > 0];
  const current = done.findIndex((d) => !d);
  ["due", "roads", "plan", "act", "share"].forEach((key, i) => {
    const el = $(`wf-step-${key}`);
    el.classList.toggle("done", done[i]);
    el.classList.toggle("current", i === current);
    el.querySelector(".wf-num").textContent = done[i] ? "✓" : String(i + 1);
  });
  $("wf-approve").disabled = !can("approve") || s.suggested === 0;
  $("wf-approve").title = can("approve") ? "" : "Your role cannot approve placements";
}

/* ----------------------------------------------------- accounts ---- */

function showLogin(message) {
  state = null;
  $("app").hidden = true;
  $("login").hidden = false;
  $("who").hidden = true;
  $("nav").hidden = true;
  if (me && me.live) {
    $("notice").textContent = "Decision support only. Not a medical device and not clinically validated. Staff must approve every plan.";
    $("footer-text").textContent = "Decision-support tool for dialysis coordination. Not a medical device and not clinically validated. Staff remain responsible for every decision. Use patient codes only.";
  }
  document.title = "Log in · DialysisLifeline";
  $("mode").textContent = "Not logged in";
  const box = $("login-error");
  box.hidden = !message;
  box.textContent = message || "";
  $("l-pass").value = "";
  (($("l-user").value) ? $("l-pass") : $("l-user")).focus();
}

function showApp() {
  $("login").hidden = true;
  $("app").hidden = false;
  $("nav").hidden = false;
  showView(VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : view);
  $("who").hidden = !(me && me.live);
  if (me && me.live) $("who-name").textContent = `${me.user} (${me.role})`;
  refresh();
}

async function boot() {
  try {
    me = await api("GET", "/api/me");
  } catch (err) {
    showError(err.message);
    return;
  }
  if (me.live && !me.authenticated) showLogin(""); else showApp();
}

// log-in niceties: show/hide password, Caps Lock hint, remember the user name (never the password)
try { $("l-user").value = store.get("last-user") || ""; } catch (e) { /* ignore */ }
$("l-show").addEventListener("click", () => {
  const input = $("l-pass"), show = input.type === "password";
  input.type = show ? "text" : "password";
  $("l-show").textContent = show ? "Hide" : "Show";
  $("l-show").setAttribute("aria-pressed", String(show));
});
$("l-pass").addEventListener("keyup", (e) => { $("caps-warn").hidden = !(e.getModifierState && e.getModifierState("CapsLock")); });
$("l-pass").addEventListener("blur", () => { $("caps-warn").hidden = true; });

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("l-submit").disabled = true; $("l-submit").textContent = "Logging in…";
  try {
    me = await api("POST", "/api/login", { username: $("l-user").value.trim(), password: $("l-pass").value });
    $("l-pass").value = "";
    store.set("last-user", $("l-user").value.trim());
    showError("");
    showApp();
  } catch (err) {
    showLogin(err.message);
  } finally {
    $("l-submit").disabled = false; $("l-submit").textContent = "Log in";
  }
});

$("logout").addEventListener("click", async () => {
  try { await api("POST", "/api/logout", {}); } catch (e) { /* already logged out */ }
  me = { authenticated: false, live: true };
  showLogin("You are logged out.");
});

$("pw-btn").addEventListener("click", () => {
  $("pw-error").hidden = true;
  $("pw-cur").value = ""; $("pw-new").value = "";
  $("pw-dialog").showModal();
  $("pw-cur").focus();
});
$("pw-cancel").addEventListener("click", () => $("pw-dialog").close());
$("pw-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("POST", "/api/password", { current: $("pw-cur").value, new: $("pw-new").value });
    $("pw-dialog").close();
    me = { authenticated: false, live: true };
    showLogin("Password changed. Please log in again.");
  } catch (err) {
    $("pw-error").hidden = false;
    $("pw-error").textContent = err.message;
  }
});

/* ----------------------------------------------------------- render ---- */

function render() {
  const focusKey = document.activeElement && document.activeElement.dataset
    ? document.activeElement.dataset.fk : null;

  if (!state.patients.some((p) => p.id === selected)) {
    const cityFirst = (typeof cityPatients === "function" && mapTown)
      ? cityPatients(mapTown)[0] : null;
    const first = state.patients.find((p) => p.status === "approved" || p.status === "suggested");
    selected = (cityFirst || first || state.patients[0] || {}).id || null;
  }
  $("notice").textContent = state.notice;
  $("max-age").textContent = state.max_report_age;
  renderMode();
  renderRole();
  renderWarnings();
  renderEscalation();
  renderNav();
  renderCheck();
  renderCredibility();
  renderFirstRun();
  renderWorkflow();
  renderSummary();
  renderPicker();
  renderMap();
  renderDetail();
  renderAttention();
  renderPlan();
  renderRoads();
  renderCentres();
  if (!$("methods").hasAttribute("open")) { /* loaded when opened */ } else loadCompare();

  if (focusKey) {                                  // keep keyboard focus after a redraw
    const again = document.querySelector(`[data-fk="${focusKey}"]`);
    if (again) again.focus();
  }
}

function renderMode() {
  $("mode").textContent = "Offline mode"
    + ` · ${plural(state.saved_reports, "saved report")}`;
}

/** Wording and buttons that depend on live/demo mode and on the user's role. */
function renderRole() {
  const live = state.live;
  $("footer-text").textContent = live
    ? "Decision-support tool for dialysis coordination. Not a medical device and not clinically validated. Road, water, vehicle and timing rules are planning assumptions that your clinical team must confirm for your region. Staff remain responsible for every decision. Use patient codes only."
    : "Student prototype with fictional data. Not a medical device, not clinically validated, not for real patients. Road, water, vehicle and timing rules are invented demo assumptions that real staff would have to confirm. There is no login or encryption: it listens on this computer only.";
  document.querySelector(".brand .tagline").textContent = live ? `${state.region_name} · dialysis planning decision support` : "Flood-time dialysis planner · student prototype";
  $("reset").textContent = live ? "Delete all saved data" : "Reset demo data";
  $("dlg-hint").textContent = live
    ? "Use a patient code like P11, never a name. Address/landmark/phone help staff reach the patient in a flood: authorised roles only, masked for viewers, audited."
    : "Fictional patients only. Use an ID like P11, never a real name. Demo address/phone are invented.";
  $("print-head").textContent = `${state.region_name} · plan printed ${new Date().toLocaleString()}`
    + (me && me.user ? ` by ${me.user}` : "") + ` · SUGGESTIONS until approved by staff`;
  $("add").hidden = !can("patients");
  $("csv").hidden = !can("export");       // least privilege: viewers cannot export records
  $("wf-csv").hidden = !can("export");
  $("approve-all").hidden = !can("approve");
  document.querySelector('label[for="import"]').hidden = !can("report");
  document.querySelector('label[for="import-patients"]').hidden = !can("patients");
  document.querySelector('label[for="import-centres"]').hidden = !can("report");
  $("reset").hidden = !can("reset");
  $("report-form").hidden = !can("report");
  $("audit").hidden = !can("audit") || !(me && me.live);
  $("f-early").disabled = !can("early_flag");
  $("early-note").textContent = can("early_flag") ? "" : "(only a doctor can change this)";
}

function centreCard(cid, c) {
  const problems = [];
  if (!c.power) problems.push("Power out");
  if (!c.water) problems.push("Water out");
  if (c.down.length) problems.push(`${c.down.length} machine(s) out of service`);
  const counts = { general: 0, hbv: 0, hcv: 0 };
  Object.values(c.all_machines).forEach((g) => { counts[g] = (counts[g] || 0) + 1; });
  const total = Object.keys(c.all_machines).length;
  const working = total - c.down.length;
  const power = h("input", { type: "checkbox", id: `c-${cid}-power`, checked: c.power });
  const water = h("input", { type: "checkbox", id: `c-${cid}-water`, checked: c.water });
  const machines = Object.entries(c.all_machines).map(([mid, group]) =>
    h("label", {}, h("input", { type: "checkbox", "data-machine": mid, checked: c.down.includes(mid) }),
      `${mid} (${group}) is out of service`));
  const save = h("button", { type: "button", class: "btn small", hidden: !can("report"),
    onclick: () => act(() => api("POST", "/api/centres", {
      centre: cid, power: power.checked, water: water.checked,
      machines_down: [...document.querySelectorAll(`#centre-${cid} [data-machine]`)].filter((i) => i.checked).map((i) => i.dataset.machine),
    })) }, "Save status");
  const nameInput = h("input", { type: "text", value: c.name || cid, maxlength: 120, "aria-label": `Name of centre ${cid}` });
  const areaInput = h("input", { type: "text", value: c.area || "", maxlength: 120, "aria-label": `Area of centre ${cid}` });
  const countInputs = Object.keys(counts).map((g) =>
    h("label", {}, `${g} machines `, h("input", { type: "number", min: 0, max: 50,
      value: counts[g], "data-count": g, "aria-label": `${g} machines at ${cid}` })));
  const node = h("div", { class: `centre${problems.length ? " problem" : ""}`, id: `centre-${cid}` },
    h("h3", {}, c.name || cid),
    h("p", { class: `status ${problems.length ? "bad" : "good"}` },
      problems.length ? `⚠ ${problems.join(" · ")} — do not send patients here until fixed`
                      : "✓ Working — power and water OK"),
    h("p", { class: "hint" }, `${working} of ${total} machines working`
      + ` (${counts.general} general · ${counts.hbv} HBV · ${counts.hcv} HCV)`
      + (c.area && c.area !== c.name ? ` · Area: ${c.area}` : "")),
    h("details", { class: "centre-edit" },
      h("summary", {}, "Edit centre data / status"),
      h("label", {}, "Centre name ", nameInput),
      h("label", {}, "Area ", areaInput),
      h("div", { class: "machine-counts" }, ...countInputs),
      h("button", { type: "button", class: "btn small", hidden: !can("report"),
        onclick: () => {
          const machinesObj = {}; let n = 0;
          node.querySelectorAll("[data-count]").forEach((input) => {
            for (let i = 0; i < Number(input.value || 0); i++) machinesObj[`${cid}-M${++n}`] = input.dataset.count;
          });
          act(() => api("POST", "/api/centres/profile",
            { centre: cid, name: nameInput.value, area: areaInput.value, machines: machinesObj }));
        } }, "Save centre data"),
      h("label", {}, power, "Has power"), h("label", {}, water, "Has water"),
      h("fieldset", {}, h("legend", {}, "Machines out of service"), ...machines), save));
  node.querySelectorAll("input").forEach((i) => { i.disabled = !can("report"); });
  return node;
}

function renderCentres() {
  if (view === "centres") store.set("centres-seen", "1");
  const curated = curatedCities();               // Sahiwal, Pakpattan, Kamalia, Dadu
  const curatedNames = new Set(curated.map((p) => p.name));
  const entries = Object.entries(state.centres);
  const main = entries.filter(([, c]) => curatedNames.has(c.city));
  const referral = entries.filter(([, c]) => !curatedNames.has(c.city));
  // city filter chips: All four demo cities, or one city
  const chips = $("centre-city-filters");
  if (chips) {
    const mk = (key, label, n) => chip(label, n, centreCity === key,
      () => { centreCity = key; renderCentres(); });
    chips.replaceChildren(
      mk("all", "All 4 demo cities", main.length),
      ...curated.map((p) => mk(p.name, townLabel(p.name),
        main.filter(([, c]) => c.city === p.name).length)));
  }
  const shownCities = centreCity === "all" ? curated
    : curated.filter((p) => p.name === centreCity);
  const box = $("centres");
  box.replaceChildren(...shownCities.map((city) => {
    const here = main.filter(([, c]) => c.city === city.name);
    return h("section", { class: "centre-city", "aria-label": `${townLabel(city.name)} centres` },
      h("h3", { class: "centre-city-h" },
        `${townLabel(city.name)} — ${plural(here.length, "centre")}`),
      h("div", { class: "centres" }, ...here.map(([cid, c]) => centreCard(cid, c))));
  }));
  const refBox = $("centres-referral");
  if (refBox) {
    refBox.replaceChildren(
      h("summary", {}, `Referral centres in other towns (advanced) — ${referral.length} centres, `
        + "only used if a patient cannot be treated in their own city"),
      h("p", { class: "hint" }, "These belong to other towns (Okara, Chichawatni, Arifwala, "
        + "Harappa). They stay out of the main list so staff see only their four demo cities. "
        + "Open this only to record a power/water problem at a referral centre."),
      h("div", { class: "centres" }, ...referral.map(([cid, c]) => centreCard(cid, c))));
  }
}

function renderEscalation() {
  const box = $("escalation"), n = state.summary.unplaced;
  box.hidden = n === 0;
  box.textContent = n === 0 ? "" :
    `${plural(n, "patient")} could not be placed safely. Coordinators should consider referral to another unit, relocation or an ambulance transfer for them; see the Act now list on the Overview page.`;
}

function renderWarnings() {
  const box = $("warnings");
  box.replaceChildren();
  box.hidden = state.warnings.length === 0;
  if (state.warnings.length) {
    box.append(h("strong", {}, "Warning: saved data problem"),
               h("ul", {}, state.warnings.map((w) => h("li", {}, w))));
  }
}

function tile(label, value, sub, alert) {
  return h("div", { class: `tile${alert ? " alert" : ""}` },
           h("dt", {}, label), h("dd", {}, value, sub ? h("small", {}, sub) : null));
}

function renderSummary() {
  const s = state.summary;
  const dueToday = state.patients.filter((p) => p.due_day === 0).length;
  const dueTomorrow = state.patients.filter((p) => p.due_day === 1);
  const early = dueTomorrow.filter((p) => p.early_ok).length;
  const act = actNowList().length;
  $("summary").replaceChildren(
    tile("Due today", `${dueToday}`, "must be treated today"),
    tile("Due tomorrow", `${dueTomorrow.length}`, early ? `${early} doctor-approved to come early` : "follow up again tomorrow"),
    tile("Safe plan ready", `${s.placed} of ${s.total}`, `${s.approved} approved · ${s.suggested} suggested`),
    tile("Act now", `${act}`, act ? "call / help first — list below" : "nobody waiting", act > 0),
    tile("Trusted roads", `${s.roads_trusted} of ${s.roads_total}`, `fresh “open”, at most ${state.max_report_age} h old`),
  );
}

function renderPicker() {
  const pick = $("pick");
  const city = (typeof mapTown !== "undefined" && mapTown) ? mapTown : defaultCity();
  const here = cityPatients(city);
  const options = here.map((p) => {
    const where = p.status === "approved" || p.status === "suggested"
      ? `${p.time} at ${p.centre_name || p.centre}` : "no safe slot — act now";
    return h("option", { value: p.id, selected: p.id === selected },
      `${p.id} (${p.home_label || p.home}) — ${where}`);
  });
  // A patient from a referral town can still be opened from the plan table;
  // say plainly that they are not on this city map instead of silently
  // showing another city's patient (the v2.10 P06-on-Sahiwal-map bug).
  const sel = state.patients.find((p) => p.id === selected);
  if (sel && !here.some((p) => p.id === sel.id)) {
    options.unshift(h("option", { value: sel.id, selected: true },
      `${sel.id} — other city, not on the ${townLabel(city)} map`));
  }
  if (!options.length) options.push(h("option", { value: "" }, "No patients in this city yet"));
  pick.replaceChildren(...options);
  pick.value = selected;
  pick.disabled = here.length === 0;
  const note = $("pick-note");
  if (note) note.textContent = `Only ${townLabel(city)} patients are listed here, `
    + "so the route always matches the map below.";
}

/* ------------------------------------------------------------- map ---- */
/* v2.6 offline-first situational map. ONE map, drawn entirely from data
   already in this app (verified town lat/lon, approximate river context,
   planner road corridors): no internet, no tiles, no API key. The v2.5
   online tile layer was removed after field screenshots showed OSM 403
   "Access blocked" tiles covering the map and a blank schematic (the old
   code toggled `.hidden` on an SVG element, which does not reflect to the
   attribute). Crisis hospitals may have no internet, so the map must not
   need it. If a region has no lat/lon, the same renderer falls back to
   schematic x/y positions and still renders. */

const MAP = { W: 720, H: 440, M: 58 };
let mapView = null;                 // {x, y, w, h} in map units; null = everything
let dragMoved = false;              // true after a drag, so the click that follows it is ignored
let mapKmPerUnit = null;            // for the scale bar (geo maps only)
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function applyViewBox() {
  const v = mapView || { x: 0, y: 0, w: MAP.W, h: MAP.H };
  $("map").setAttribute("viewBox", `${v.x} ${v.y} ${v.w} ${v.h}`);
  $("map").classList.toggle("zoomed", Boolean(mapView));
  // north arrow + scale bar stay pinned to the visible corner at any zoom
  const hud = document.getElementById("map-hud");
  if (hud) {
    const s = v.w / MAP.W;
    hud.setAttribute("transform", `translate(${v.x + 14 * s} ${v.y + v.h - 16 * s}) scale(${s})`);
  }
}

/** factor < 1 zooms in. (cx, cy) is the map point that stays under the cursor. */
function zoomMap(factor, cx, cy) {
  const v = mapView || { x: 0, y: 0, w: MAP.W, h: MAP.H };
  const w = clamp(v.w * factor, MAP.W / 7, MAP.W), h = w * MAP.H / MAP.W;
  const fx = cx === undefined ? 0.5 : (cx - v.x) / v.w, fy = cy === undefined ? 0.5 : (cy - v.y) / v.h;
  const x = clamp(v.x + (v.w - w) * fx, 0, MAP.W - w), y = clamp(v.y + (v.h - h) * fy, 0, MAP.H - h);
  mapView = w >= MAP.W - 0.5 ? null : { x, y, w, h };
  applyViewBox();
  hidePop();
}

function mapPoint(event) {
  const map = $("map"), pt = map.createSVGPoint();
  pt.x = event.clientX; pt.y = event.clientY;
  return pt.matrixTransform(map.getScreenCTM().inverse());
}

function setupMapControls() {
  const map = $("map");
  $("zoom-in").addEventListener("click", () => zoomMap(0.65));
  $("zoom-out").addEventListener("click", () => zoomMap(1 / 0.65));
  $("zoom-reset").addEventListener("click", () => { mapView = null; applyViewBox(); hidePop(); });
  const fullBtn = $("map-full");
  if (fullBtn) fullBtn.addEventListener("click", async () => {
    const box = $("map-box");
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if (box.requestFullscreen) await box.requestFullscreen();
      else box.classList.toggle("stretched");
    } catch (e) { box.classList.toggle("stretched"); }
  });
  // Ctrl + scroll (or a trackpad pinch) zooms; a plain scroll still scrolls the page
  map.addEventListener("wheel", (event) => {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    const p = mapPoint(event);
    zoomMap(event.deltaY < 0 ? 0.82 : 1 / 0.82, p.x, p.y);
  }, { passive: false });
  map.addEventListener("dblclick", (event) => {
    if (event.target.closest(".road-g, .place-g")) return;
    const p = mapPoint(event);
    zoomMap(0.55, p.x, p.y);
  });

  // drag to pan (mouse + one finger); two fingers pinch to zoom
  const pointers = new Map();
  let drag = null, pinch = null;
  map.addEventListener("pointerdown", (event) => {
    if (event.button !== undefined && event.button !== 0 && event.pointerType === "mouse") return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), view: mapView ? { ...mapView } : null };
      drag = null;
    } else if (pointers.size === 1) {
      const v = mapView || { x: 0, y: 0, w: MAP.W, h: MAP.H };
      drag = { x: event.clientX, y: event.clientY, view: { ...v }, scale: v.w / (map.clientWidth || MAP.W) };
      dragMoved = false;
    }
  });
  map.addEventListener("pointermove", (event) => {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch.d > 0 && Math.abs(d - pinch.d) > 4) {
        dragMoved = true;
        mapView = pinch.view;
        zoomMap(pinch.d / d);
        pinch = { d, view: mapView ? { ...mapView } : null };
      }
      return;
    }
    if (!drag) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!dragMoved && Math.hypot(dx, dy) < 5) return;
    if (!dragMoved) { dragMoved = true; map.classList.add("dragging"); try { map.setPointerCapture(event.pointerId); } catch (e) { /* older browser */ } hidePop(); hideTip(); }
    mapView = { ...drag.view,
      x: clamp(drag.view.x - dx * drag.scale, 0, MAP.W - drag.view.w),
      y: clamp(drag.view.y - dy * drag.scale, 0, MAP.H - drag.view.h) };
    if (mapView.w >= MAP.W - 0.5) mapView = null;
    applyViewBox();
  });
  const stop = (event) => {
    pointers.delete(event.pointerId);
    if (pointers.size < 2) pinch = null;
    if (pointers.size === 0) { drag = null; map.classList.remove("dragging"); setTimeout(() => { dragMoved = false; }, 0); }
  };
  map.addEventListener("pointerup", stop);
  map.addEventListener("pointercancel", stop);
}

/* tooltip (hover or keyboard focus) and popover (click or Enter) */
function anchorBox(el) {
  const box = $("map-box").getBoundingClientRect(), r = el.getBoundingClientRect();
  return { x: r.left - box.left, y: r.top - box.top, w: r.width, h: r.height, boxW: box.width, boxH: box.height };
}
function place(el, a) {
  el.style.left = "0px"; el.style.top = "0px";
  const w = el.offsetWidth, h = el.offsetHeight;
  let x = a.x + a.w / 2 - w / 2, y = a.y - h - 8;
  if (y < 4) y = a.y + a.h + 8;                      // no room above: put it below
  el.style.left = `${clamp(x, 4, Math.max(4, a.boxW - w - 4))}px`;
  el.style.top = `${clamp(y, 4, Math.max(4, a.boxH - h - 4))}px`;
}
function showTip(el, text) {
  if (!$("map-pop").hidden) return;
  const tip = $("map-tip");
  tip.textContent = text;
  tip.hidden = false;
  place(tip, anchorBox(el));
}
const hideTip = () => { $("map-tip").hidden = true; };
function hidePop() { $("map-pop").hidden = true; document.querySelectorAll(".road-g.on").forEach((g) => g.classList.remove("on")); }
function showPop(el, ...nodes) {
  hideTip();
  const pop = $("map-pop");
  pop.replaceChildren(h("button", { type: "button", class: "icon-btn close", "aria-label": "Close details", onclick: () => { hidePop(); el.focus && el.focus(); } }, "×"), ...nodes.filter(Boolean));
  pop.hidden = false;
  place(pop, anchorBox(el));
  const first = pop.querySelector("button:not(.close)");
  if (first) first.focus();
}
document.addEventListener("keydown", (event) => { if (event.key === "Escape") hidePop(); });
document.addEventListener("pointerdown", (event) => {
  if (!$("map-pop").hidden && !event.target.closest("#map-pop") && !event.target.closest(".road-g, .place-g")) hidePop();
});

const placeLabel = (name) => {
  const p = (state.places || []).find((q) => q.name === name);
  if (!p || !p.label) return name;
  if (p.level === "local" && p.parent) {
    const town = (state.places || []).find((q) => q.name === p.parent);
    if (town && town.label && p.kind !== "centre") return `${p.label}, ${town.label} (${name})`;
  }
  return `${p.label} (${name})`;
};
function roadText(r) {
  const age = r.reported_at || r.source !== "no report yet" ? `report ${r.hours_old} h old` : "no report yet";
  return `${placeLabel(r.a)}–${placeLabel(r.b)}: ${r.status}, ${r.trusted ? "trusted" : "NOT trusted (" + r.trust_note + ")"}, ${age}, water ${r.water_cm} cm, ${r.km} km (demo planning length). Approximate corridor, not navigation.`;
}

function usedBy(a, b) {
  const uses = (path) => path.some((n, i) => i + 1 < path.length && ((n === a && path[i + 1] === b) || (n === b && path[i + 1] === a)));
  return state.patients.filter((p) => (p.status === "approved" || p.status === "suggested") && (uses(p.route) || uses(p.back))).map((p) => p.id);
}

function roadPopover(r, el) {
  el.classList.add("on");
  const users = usedBy(r.a, r.b);
  const nodes = [
    h("h4", {}, `Road ${placeLabel(r.a)} – ${placeLabel(r.b)}`),
    h("p", {}, h("span", { class: `badge ${r.trusted ? "trusted" : "untrusted"}` }, r.trusted ? "✓ Trusted" : "✕ Not trusted"), ` ${r.status}`),
    h("p", { class: "hint" }, `${r.km} km · water ${r.water_cm} cm · ${r.reported_at ? `reported ${r.hours_old} h ago` : r.source}`),
    r.trusted ? null : h("p", { class: "hint" }, `Reason: ${r.trust_note}.`),
    h("p", { class: "hint" }, users.length ? `Used by the routes of: ${users.join(", ")}` : "Not used by any current route."),
  ];
  if (can("report")) nodes.push(quickButtons(r));
  showPop(el, ...nodes);
}

function placePopover(place, el) {
  const nodes = [h("h4", {}, `${place.kind === "centre" ? "Demo centre" : place.kind === "junction" ? "Junction" : isLocal(place) ? "Village / area" : "Town"} ${placeLabel(place.name)}`)];
  if (place.label) nodes.push(h("p", { class: "hint" }, place.kind === "centre"
    ? "Demo centre at a real town: machines and slots are invented, not a real dialysis unit."
    : isLocal(place)
    ? `Real village/area name in ${townLabel(place.parent)}; position is an approximate demo layout. Patients are fictional.`
    : "Real town; patients shown here are fictional."));
  if (place.kind === "village") {
    const here = state.patients.filter((p) => p.home === place.name);
    nodes.push(here.length ? h("p", { class: "hint" }, `${plural(here.length, "patient")} live here. Choose one to show the routes:`)
                           : h("p", { class: "hint" }, "No patients live here."));
    if (here.length) nodes.push(h("div", { class: "quick" }, here.map((p) =>
      h("button", { type: "button", class: "btn small", onclick: () => { hidePop(); select(p.id); } }, `${p.id} ${ICON[p.status]}`))));
  } else if (place.kind === "centre") {
    const c = state.centres[place.name];
    const issues = [!c.power && "no power", !c.water && "no water", c.down.length && `${c.down.length} machine(s) out of service`].filter(Boolean);
    nodes.push(h("p", {}, issues.length ? h("span", { class: "bad-text" }, `Problem: ${issues.join(", ")}`) : "Working normally"),
      h("p", { class: "hint" }, `Machines in use: ${Object.entries(c.machines).map(([m, g]) => `${m} (${g})`).join(", ") || "none"}`),
      h("p", { class: "hint" }, `${plural(state.patients.filter((p) => p.centre === place.name && (p.status === "approved" || p.status === "suggested")).length, "patient")} planned here.`));
    if (can("report")) nodes.push(h("div", { class: "quick" }, h("button", { type: "button", class: "btn small", onclick: () => { hidePop(); showView("centres", true); } }, "Update centre status")));
  } else {
    nodes.push(h("p", { class: "hint" }, "A junction: routes pass through here; treatment happens at the town demo centre."));
  }
  showPop(el, ...nodes);
}

/* Town-label placement so names do not collide at the default view.
   [dx, dy, anchor] relative to the node; default is above-centre. */
const LABEL_POS = {
  V1: [-6, 30, "middle"],   // Chichawatni below its node
  V2: [0, -24, "middle"],   // Kamalia
  V3: [4, 32, "middle"],    // Arifwala
  J1: [-24, -14, "end"],    // Harappa left
  J2: [20, -16, "start"],   // Yousafwala right
  C1: [-20, 26, "end"],     // Sahiwal lower-left
  C2: [0, -26, "middle"],   // Okara
  V4: [0, 32, "middle"],    // Pakpattan
};

function corridorPath(x1, y1, x2, y2, bend) {
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
  const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
  const cx = mx - dy / len * len * bend, cy = my + dx / len * len * bend;
  return { d: `M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`,
           mx: (x1 + 2 * cx + x2) / 4, my: (y1 + 2 * cy + y2) / 4 };
}

/* Two-level map (v2.7): district view -> click a town -> its local map.
   Local villages/centres are real planner nodes, so the picture and the
   plan always agree. Everything is drawn offline from app data. */
let mapTown = "C1";                 // selected city anchor (default Sahiwal)
const placeByName = (name) => (state.places || []).find((p) => p.name === name);
const isLocal = (p) => p && p.level === "local";
const townOfPlace = (p) => (isLocal(p) ? p.parent : p.name);
const townAnchors = () => state.places.filter((p) => !isLocal(p));
const townLabel = (town) => { const p = placeByName(town); return p && p.label ? p.label : town; };
function townStats(town) {
  const patients = state.patients.filter((p) => {
    const home = placeByName(p.home);
    return home && townOfPlace(home) === town;
  });
  const actIds = new Set(actNowList().map((p) => p.id));
  const centres = state.places.filter((p) => p.kind === "centre" && townOfPlace(p) === town);
  return { patients: patients.length,
           act: patients.filter((p) => actIds.has(p.id)).length,
           centres: centres.length };
}
/* v2.9 city-focused map: ONE selected city at a time (default Sahiwal).
   Spread-out schematic layout designed for readability -- villages on a
   wide ring, centres in the middle -- instead of squeezed lat/lon offsets
   with long gateway lines (the v2.7/2.8 screenshot problem). Positions are
   approximate and labelled as such; patient pins are area-level only. */
/* v2.12 curated demo: four clearly visible city maps.
   Sahiwal (main, 3 centres), Pakpattan (Sutlej flood belt, P09 act-now
   story), Kamalia (Ravi side) and Dadu, Sindh (most vulnerable city
   case, docs/VULNERABLE_CITY.md -- inside the app with its own centres,
   patients and roads, not only a sample file). Every other town is a
   referral arrow only -- fewer maps, each readable. A ward running its
   own city file gets its own city as the map (see docs/CITY_FOCUS.md). */
const CURATED_CITIES = ["sahiwal", "pakpattan", "kamalia", "dadu"];
function curatedCities() {
  const anchors = townAnchors();
  const picked = CURATED_CITIES.map((name) =>
    anchors.find((p) => (p.label || "").toLowerCase() === name)).filter(Boolean);
  return picked.length ? picked : anchors.slice(0, 1);
}
const plainPlace = (name) => {
  const place = placeByName(name);
  return place && place.label ? place.label : name;
};
const patientCity = (p) => {
  const home = placeByName(p.home);
  return home ? townOfPlace(home) : null;
};
const cityPatients = (town) => state.patients.filter((p) => patientCity(p) === town);

function openLocalMap(town, keepPatient = false) {
  if (!placeByName(town)) return;
  if (!curatedCities().some((p) => p.name === town)) town = defaultCity();
  mapTown = town; mapView = null; hidePop(); hideTip();
  // City and patient always agree: switching city selects that city's
  // first patient, so the dropdown, map route and instruction card match.
  if (!keepPatient) {
    const here = cityPatients(mapTown);
    if (here.length) selected = here[0].id;
  }
  render();
}
function closeLocalMap() { openLocalMap(defaultCity()); }
function defaultCity() {
  const anchors = townAnchors();
  const sahiwal = anchors.find((p) => (p.label || "").toLowerCase().includes("sahiwal"));
  return sahiwal ? sahiwal.name : (anchors[0] || {}).name;
}
function renderMapChrome() {
  const crumb = $("map-crumb-text"), towns = $("map-towns");
  if (!crumb || !towns) return;
  const st = townStats(mapTown);
  crumb.replaceChildren(h("span", {},
    h("strong", {}, `${townLabel(mapTown)} — simple city diagram`),
    ` · ${st.centres} centre${st.centres === 1 ? "" : "s"} · ${st.patients} patient${st.patients === 1 ? "" : "s"}`
    + (st.act ? ` · ${st.act} act now` : "") + ". Choose a city:"));
  towns.replaceChildren(...curatedCities().map((p) => {
    const t = townStats(p.name);
    return h("button", { type: "button", class: `btn small town-chip${mapTown === p.name ? " on" : ""}`,
      "aria-pressed": String(mapTown === p.name),
      onclick: () => openLocalMap(p.name) },
      `${p.label || p.name} · ${t.patients} patient${t.patients === 1 ? "" : "s"}`
      + (t.act ? ` · ${t.act} act now` : ""));
  }));
  const toggle = $("map-all-roads");
  if (toggle) {
    toggle.checked = showAllMapRoads;
    toggle.onchange = () => { showAllMapRoads = toggle.checked; renderMap(); };
  }
  const preview = $("map-preview-text");
  if (preview) preview.textContent =
    `${townLabel(mapTown)}: ${st.centres} dialysis centre${st.centres === 1 ? "" : "s"}, `
    + `${st.patients} patients${st.act ? `, ${st.act} act now` : ""}. `
    + "A simple diagram: villages on the left, centres on the right, only the direct "
    + "village-to-centre roads drawn. The Map tab works fully offline.";
}

/* v2.11 clean two-column diagram. The ring layout still drew a mesh
   (every village to every centre, village-to-village, centre-to-centre)
   and labels/pins collided in field screenshots. Now: villages in one
   left column with labels to their left, centres in one right column
   with labels below, patient pins above their home village, and only
   direct village->centre roads drawn unless "show all roads" is on.
   Rows are evenly spread, so no label or pin can overlap another
   (checked by tests/test_v211_clarity.py replica of this layout). */
const CITY_COL = { villageX: 235, centreX: 525, top: 88, bottom: 376 };
function spreadRows(n, top, bottom) {
  if (n <= 1) return [(top + bottom) / 2];
  return Array.from({ length: n }, (_, i) => top + i * (bottom - top) / (n - 1));
}
function cityLayout(places, town) {
  const villages = places.filter((p) => p.kind === "village" && p.name !== town);
  const centres = places.filter((p) => p.kind === "centre");
  const pos = {};
  spreadRows(villages.length, CITY_COL.top, CITY_COL.bottom)
    .forEach((y, i) => { pos[villages[i].name] = [CITY_COL.villageX, y]; });
  spreadRows(centres.length, 110, 330)
    .forEach((y, i) => { pos[centres[i].name] = [CITY_COL.centreX, y]; });
  return pos;
}
const roadKind = (r) => r.status === "blocked" ? "blocked"
  : r.status === "unknown" ? "unknown" : !r.trusted ? "stale" : "ok";
const ROAD_WORD = { ok: "CLEAR", blocked: "BLOCKED", unknown: "UNKNOWN", stale: "TOO OLD" };

function renderMap() {
  const map = $("map");
  hidePop(); hideTip();
  map.replaceChildren();
  const { W, H } = MAP;
  if (!mapTown || !placeByName(mapTown)) mapTown = defaultCity();
  if (!curatedCities().some((p) => p.name === mapTown)) mapTown = defaultCity();
  const citySet = new Set(state.places
    .filter((p) => p.name === mapTown || p.parent === mapTown).map((p) => p.name));
  const visiblePlaces = state.places.filter((p) => citySet.has(p.name)
    && (p.kind === "centre" || (p.kind === "village" && p.name !== mapTown)));
  const pos = cityLayout(visiblePlaces, mapTown);
  const kindOf = (name) => (placeByName(name) || {}).kind;
  const isDirect = (r) => {
    const ka = kindOf(r.a), kb = kindOf(r.b);
    return (ka === "village" && kb === "centre") || (ka === "centre" && kb === "village");
  };
  const visibleRoads = state.roads.filter((r) => pos[r.a] && pos[r.b]
    && (showAllMapRoads || isDirect(r)));
  mapKmPerUnit = null;
  $("map-note").textContent =
    `Read it left to right: patient homes (villages/areas) on the left, dialysis centres `
    + `on the right. Only direct village-to-centre roads are drawn`
    + (showAllMapRoads ? " (all roads shown — advanced)" : "")
    + ". Green = clear, red = blocked, amber/grey = unknown or report too old. "
    + "Simple diagram, not to scale and not navigation. No internet needed.";
  $("map-h").textContent = `${townLabel(mapTown)} city diagram (works offline)`;
  renderMapChrome();

  const p = state.patients.find((q) => q.id === selected);
  const placed = p && (p.status === "approved" || p.status === "suggested");
  const routeKeys = new Set();
  if (placed) {
    for (const path of [p.route, p.back]) {
      for (let i = 0; i + 1 < path.length; i++) {
        routeKeys.add([path[i], path[i + 1]].sort().join("|"));
      }
    }
  }
  const onRoute = (r) => routeKeys.has([r.a, r.b].sort().join("|"));

  // column headings
  for (const [x, text] of [[CITY_COL.villageX, "Villages / areas — patient homes"],
                           [CITY_COL.centreX, "Dialysis centres"]]) {
    const head = svg("text", { class: "col-head", x, y: 30 }, map, text);
    head.setAttribute("text-anchor", "middle");
  }

  // 1. roads (faded when another patient's route is highlighted)
  for (const r of visibleRoads) {
    const [x1, y1] = pos[r.a], [x2, y2] = pos[r.b];
    const kind = roadKind(r);
    const faded = placed && !onRoute(r);
    const g = svg("g", { class: `road-g${faded ? " faded" : ""}`, tabindex: 0, role: "button",
      "aria-label": `Road ${plainPlace(r.a)} to ${plainPlace(r.b)}: ${ROAD_WORD[kind].toLowerCase()}. Press Enter for details.` }, map);
    svg("path", { class: "hit", d: `M ${x1} ${y1} L ${x2} ${y2}`, fill: "none" }, g);
    svg("path", { class: `road ${kind}`, d: `M ${x1} ${y1} L ${x2} ${y2}`, fill: "none" }, g);
    if (kind !== "ok") {   // plain word on every problem road
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
      const word = ROAD_WORD[kind];
      svg("rect", { class: `road-word-bg ${kind}`, x: mx - word.length * 4.4 - 5,
        y: my - 10, width: word.length * 8.8 + 10, height: 20, rx: 9 }, g);
      const t = svg("text", { class: `road-word ${kind}`, x: mx, y: my }, g, word);
      t.setAttribute("text-anchor", "middle");
    }
    const open = () => { if (!dragMoved) roadPopover(r, g); };
    g.addEventListener("pointerenter", () => showTip(g, roadText(r)));
    g.addEventListener("pointerleave", hideTip);
    g.addEventListener("focus", () => showTip(g, roadText(r)));
    g.addEventListener("blur", hideTip);
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  }

  // 2. selected patient route, bold over the faded roads
  const drawRoute = (path, kind, dy) => {
    for (let i = 0; i + 1 < path.length; i++) {
      if (!pos[path[i]] || !pos[path[i + 1]]) continue;
      const [x1, y1] = pos[path[i]], [x2, y2] = pos[path[i + 1]];
      svg("path", { class: `route ${kind}`, d: `M ${x1} ${y1 + dy} L ${x2} ${y2 + dy}`, fill: "none" }, map);
      const angle = Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI;
      svg("polygon", { class: `arrow ${kind}`, points: "-8,-7 8,0 -8,7",
        transform: `translate(${(x1 + x2) / 2} ${(y1 + y2) / 2 + dy}) rotate(${angle})`,
        stroke: "#fff", "stroke-width": 1 }, map);
    }
  };
  if (placed && patientCity(p) === mapTown) {
    drawRoute(p.back, "back", 5);
    drawRoute(p.route, "out", -5);
  }

  // 3. places: village labels left of node, centre labels below node
  for (const place of visiblePlaces) {
    const [x, y] = pos[place.name];
    const c = place.kind === "centre" ? state.centres[place.name] : null;
    const bad = c && (!c.power || !c.water);
    const g = svg("g", { class: "place-g", tabindex: 0, role: "button",
      "aria-label": `${place.kind} ${plainPlace(place.name)}${bad ? ", has a problem" : ""}. Press Enter for details.` }, map);
    if (placed && (place.name === p.home || place.name === p.centre)) {
      svg("circle", { class: "ring", cx: x, cy: y, r: 24 }, g);
    }
    const R = 15;
    if (place.kind === "centre") {
      svg("rect", { class: `node centre${bad ? " problem" : ""}`, x: x - R - 1, y: y - R - 1, width: 2 * R + 2, height: 2 * R + 2, rx: 7 }, g);
      svg("text", { class: "centre-cross", x, y: y - R - 4 }, g, "+");
    } else {
      svg("circle", { class: "node", cx: x, cy: y, r: R }, g);
    }
    svg("text", { class: "node-label", x, y }, g, place.name);
    const labelText = place.kind === "centre" && c && c.name ? c.name : (place.label || place.name);
    const label = place.kind === "centre"
      ? svg("text", { class: "town-label", x, y: y + 36 }, g, labelText)
      : svg("text", { class: "town-label", x: x - 23, y: y + 5 }, g, labelText);
    label.setAttribute("text-anchor", place.kind === "centre" ? "middle" : "end");
    if (bad) {
      const warn = svg("text", { class: "centre-warn", x, y: y + 54 }, g,
        !c.power && !c.water ? "⚠ power + water out" : !c.power ? "⚠ power out" : "⚠ water out");
      warn.setAttribute("text-anchor", "middle");
    }
    const tip = place.kind === "centre" && c
      ? `${labelText}: power ${c.power ? "yes" : "NO"}, water ${c.water ? "yes" : "NO"}`
      : `Village/area ${plainPlace(place.name)}`;
    const open = () => { if (!dragMoved) placePopover(place, g); };
    g.addEventListener("pointerenter", () => showTip(g, tip));
    g.addEventListener("pointerleave", hideTip);
    g.addEventListener("focus", () => showTip(g, tip));
    g.addEventListener("blur", hideTip);
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  }

  // 4. patient pins above their home village (never over a label)
  const actIds = new Set(actNowList().map((q) => q.id));
  const byHome = {};
  for (const q of cityPatients(mapTown)) {
    if (!pos[q.home]) continue;
    const idx = byHome[q.home] = (byHome[q.home] || 0) + 1;
    const [hx, hy] = pos[q.home];
    const x = hx + 30 + (idx - 1) * 30, y = hy - 22;
    const kind = actIds.has(q.id) ? "act" : q.due_day === 0 ? "due" : "ok";
    const g = svg("g", { class: `patient-pin ${kind}${q.id === selected ? " sel" : ""}`,
      tabindex: 0, role: "button",
      "aria-label": `Patient ${q.id}, home area ${q.home_label || q.home}, ${dueLabel(q)}, ${q.status}. Press Enter to select.` }, map);
    svg("circle", { class: "pin-dot", cx: x, cy: y, r: 13 }, g);
    svg("text", { class: "pin-label", x, y }, g, q.id);
    const open = () => { if (!dragMoved) select(q.id); };
    g.addEventListener("pointerenter", () => showTip(g,
      `${q.id} — home ${q.home_label || q.home} · ${dueLabel(q)} · ${q.status}`
      + (q.centre ? ` · go to ${q.centre_name || q.centre}, ${q.time}` : " · no safe slot — act now")));
    g.addEventListener("pointerleave", hideTip);
    g.addEventListener("focus", () => showTip(g, `${q.id} home ${q.home_label || q.home}`));
    g.addEventListener("blur", hideTip);
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  }

  // 5. referral towns: one quiet line at the bottom, no arrows or clutter
  const referral = new Set();
  for (const r of state.roads) {
    const inside = citySet.has(r.a) ? r.a : citySet.has(r.b) ? r.b : null;
    const outside = inside === r.a ? r.b : inside === r.b ? r.a : null;
    if (!inside || !outside || citySet.has(outside)) continue;
    const outPlace = placeByName(outside);
    const town = outPlace ? townOfPlace(outPlace) : outside;
    if (town !== mapTown) referral.add(townLabel(town));
  }
  if (referral.size) {
    const line = svg("text", { class: "referral-line", x: W / 2, y: H - 14 }, map,
      `Referral towns (phone/ambulance only): ${[...referral].join(" · ")}`);
    line.setAttribute("text-anchor", "middle");
  }
  applyViewBox();
  $("map-desc").textContent =
    `Simple diagram of ${townLabel(mapTown)}: villages on the left, centres on the right, `
    + `${visibleRoads.length} direct roads drawn. `
    + (placed && patientCity(p) === mapTown
      ? `Patient ${p.id} route: ${p.route.map(plainPlace).join(" to ")}.`
      : "No route for this city selected.");
}

/* ----------------------------------------------- selected patient ---- */

/* Plain-words instruction staff can read to the patient/family on the phone. */
function tellPatientCard(p) {
  const lead = state.timing.pickup_lead_hours, session = state.timing.session_hours;
  const home = p.home_label || plainPlace(p.home);
  const phoneLine = p.phone === "yes"
    ? `Phone the patient${p.phone_number ? ` (${p.phone_number})` : ""} and confirm they understood.`
    : "No phone: send word through family, a neighbour or the community worker today.";
  if (p.status === "approved" || p.status === "suggested") {
    const centre = p.centre_name || plainPlace(p.centre);
    const routeNames = [...new Set(p.route.map(plainPlace))].join(" → ");
    const avoid = state.roads
      .filter((r) => (r.a === p.home || r.b === p.home) && !r.trusted)
      .map((r) => `${plainPlace(r.a)} → ${plainPlace(r.b)} (${ROAD_WORD[roadKind(r)].toLowerCase()})`);
    return h("div", { class: "tell-card" },
      h("h4", {}, `📞 Tell the patient (${p.id})`),
      h("ol", { class: "tell-list" },
        h("li", {}, `Go to `, h("strong", {}, centre),
          p.local_centre ? " (in your own city)." : " (referral — no safe local slot)."),
        h("li", {}, `Leave home (${home}) by `, h("strong", {}, hourLabel(p.start - lead)),
          ` by ${p.vehicle}. Session ${p.time} to ${hourLabel(p.start + session)}.`),
        h("li", {}, `Route: ${routeNames}. These roads are reported clear. Journey about ${mins(p.out_minutes)}.`),
        avoid.length ? h("li", {}, h("strong", {}, "Do NOT use: "), avoid.join("; ") + ".")
                     : h("li", {}, "No blocked road from your village right now."),
        h("li", {}, `After treatment, return the same way. Leave the centre at ${hourLabel(p.start + session)}.`),
        h("li", {}, "If water rises or the road looks unsafe, STOP, go back to a safe place "
          + "and phone the centre. Never cross deep water to reach dialysis.")),
      h("p", { class: "hint" }, phoneLine
        + (p.status === "suggested" ? " Approve this suggestion first, then tell the patient." : "")));
  }
  return h("div", { class: "tell-card act" },
    h("h4", {}, `⚠ Tell the patient (${p.id}) — do not travel yet`),
    h("ol", { class: "tell-list" },
      h("li", {}, h("strong", {}, "Do NOT travel today. "),
        `There is no safe road/slot from ${home} right now.`),
      h("li", {}, "Staff are arranging referral to another unit, relocation closer to a "
        + "centre, or an ambulance transfer. Keep the patient safe and dry at home."),
      h("li", {}, "Follow up again today and tomorrow; a fresh road report may open a safe route.")),
    h("p", { class: "hint" }, phoneLine));
}

function renderDetail() {
  const box = $("detail");
  const p = state.patients.find((q) => q.id === selected);
  if (!p) { box.replaceChildren(h("p", { class: "hint" }, "No patients yet. Use Add patient.")); return; }
  const lead = state.timing.pickup_lead_hours, session = state.timing.session_hours;
  const head = h("dl", { class: "kv" },
    h("dt", {}, "Patient"), h("dd", {}, `${p.id} (${p.group}, ${p.vehicle}, home area ${p.home_label || p.home})`),
    h("dt", {}, "Home address"), h("dd", {}, p.address || "not recorded"),
    h("dt", {}, "Schedule"), h("dd", {}, p.schedule || "not recorded"),
    h("dt", {}, "Due"), h("dd", {}, dueLabel(p) + (p.due_day === 1 && p.early_ok ? " (doctor approved an early session)" : "")),
    h("dt", {}, "Phone"), h("dd", {}, p.phone === "yes"
      ? `staff can reach the patient${p.phone_number ? ` (${p.phone_number})` : ""}`
      : "NO phone contact — use family / neighbour / community worker"),
    h("dt", {}, "Status"), h("dd", {}, badge(p.status)),
    h("dt", {}, "Follow-up call"), h("dd", {}, `${p.call}`
      + (p.call_detail ? ` — model confidence: ${p.call_detail.confidence} (margin ${p.call_detail.margin}). ` : " ")
      + "Advisory only: synthetic-data demo model, a reminder prompt that never overrides safety rules. Staff decide."));
  if (p.status === "approved" || p.status === "suggested") {
    box.replaceChildren(tellPatientCard(p), head, h("dl", { class: "kv" },
      h("dt", {}, "Centre"), h("dd", {}, `${p.centre_name || p.centre} (${p.centre}), machine ${p.machine}`
        + (p.local_centre ? " — in the patient's own city" : " — REFERRAL outside the patient's city (no local safe/suitable slot)")),
      h("dt", {}, "Session"), h("dd", {}, `${p.time} to ${hourLabel(p.start + session)} (${session} h)`)),
      h("div", { class: "route-line" }, h("span", { class: "swatch out" }),
        h("span", {}, h("strong", {}, "Outward "), `${arrow(p.route)} · ${mins(p.out_minutes)} · leave ${hourLabel(p.start - lead)}`)),
      h("div", { class: "route-line" }, h("span", { class: "swatch back" }),
        h("span", {}, h("strong", {}, "Return "), `${arrow(p.back)} · ${mins(p.back_minutes)} · leave ${hourLabel(p.start + session)}`)),
      h("div", { class: "why-box" },
        h("p", {}, h("strong", {}, "Why this suggestion? "),
          `Machine ${p.machine} matches the ${p.group} infection group, the session fits the due day, `
          + "and both the outward and return routes use only trusted roads that are shallow enough "
          + `for a ${p.vehicle}. Round trip about ${mins(p.minutes)}.`),
        h("p", { class: "hint" }, "This is a suggestion from the planner. Staff approve it, then phone the patient."),
        p.evidence ? h("p", { class: "hint" }, h("strong", {}, "Evidence: "), p.evidence.objective
          + ` Roads used: ${p.evidence.roads_used.join(", ")}. Oldest report on this route: `
          + `${p.evidence.oldest_report_hours} h (limit ${p.evidence.report_age_limit_hours} h).`
          + (p.evidence.rejected.length ? ` Rejected alternatives: ${p.evidence.rejected.join("; ")}.` : "")) : null),
      approvalButton(p));
  } else {
    box.replaceChildren(tellPatientCard(p), head, h("p", {}, "This patient could not be placed safely:"),
      h("ul", {}, p.why.map((w) => h("li", {}, w))),
      h("div", { class: "why-box" },
        h("p", {}, h("strong", {}, "What staff should do: "),
          "do not send this patient on an untrusted or too-deep road. Arrange referral to another unit, "
          + "relocation closer to a centre, or an ambulance transfer, and keep checking for fresh road reports.")));
  }
}

function approvalButton(p) {
  if (!can("approve")) return null;
  if (p.status === "suggested") {
    return h("button", { type: "button", class: "btn primary", "data-fk": `approve-${p.id}`, onclick: () => approve(p) }, `Approve ${p.id}`);
  }
  if (p.status === "approved") {
    return h("button", { type: "button", class: "btn", "data-fk": `approve-${p.id}`, onclick: () => unapprove(p.id) }, `Withdraw approval for ${p.id}`);
  }
  return null;
}

function renderAttention() {
  const act = actNowList();
  $("act-now-list").replaceChildren(act.length === 0
    ? h("p", { class: "empty" }, "Nobody needs help or a follow-up call right now. Follow up every patient again tomorrow.")
    : h("ol", { class: "act-list" }, act.map((p, i) => {
        const placed = p.status === "approved" || p.status === "suggested";
        const action = p.status === "approval_invalid"
          ? "Approval is no longer safe. Review now — do not send the patient until staff re-approve a safe slot or arrange referral / ambulance transfer."
          : p.status === "unplaced"
          ? "No safe slot. Arrange referral to another unit, relocation closer to a centre, or an ambulance transfer today, and keep checking for fresh road reports. Never use an untrusted or too-deep road."
          : p.phone === "no"
          ? `Follow-up needed today and no phone contact: reach ${p.id} through family, a neighbour or a community worker. Confirm ${p.centre}, ${p.time}, the ${p.vehicle} and the leaving time.`
          : `Phone today: confirm ${p.centre}, ${p.time}, the ${p.vehicle} and the leaving time, and ask about symptoms since the last session.`;
        return h("li", { class: `act-item ${placed ? "call" : "urgent"}` },
          h("span", { class: "act-order", "aria-label": `Call order ${i + 1}` }, String(i + 1)),
          h("div", { class: "act-body" },
            h("p", { class: "act-head" }, h("strong", {}, p.id), " ", badge(p.status),
              ` · ${dueLabel(p)} · lives in ${placeLabel(p.home)} · ${p.vehicle} · ${p.phone === "yes" ? "phone: yes" : "phone: NO"}`),
            placed ? null : h("ul", { class: "act-why" }, p.why.map((w) => h("li", {}, w))),
            h("p", { class: "act-action" }, h("strong", {}, "Next action: "), action),
            h("button", { type: "button", class: "btn small", onclick: () => { select(p.id, true); } },
              placed ? "Show route on city map" : "Show on city map")));
      })));
}

/* ------------------------------------------------------ plan table ---- */

function cell(label, ...kids) { return h("td", { "data-label": label }, ...kids); }

const NEEDS = (p) => p.status === "unplaced" || p.status === "approval_invalid";
const URGENCY = { approval_invalid: 0, unplaced: 1, suggested: 2, approved: 3 };

function chip(label, count, active, onclick) {
  return h("button", { type: "button", class: "chip", "aria-pressed": String(active), onclick },
    label, h("span", { class: "n" }, `(${count})`));
}

function visiblePatients() {
  const q = planQuery.trim().toLowerCase();
  let rows = state.patients.filter((p) =>
    planFilter === "all" || (planFilter === "attention" ? NEEDS(p) : p.status === planFilter));
  if (q) {
    rows = rows.filter((p) => [p.id, p.home, p.group, p.vehicle, p.centre || "", p.machine || "", p.status, LABEL[p.status]]
      .join(" ").toLowerCase().includes(q));
  }
  const by = {
    id: (a, b) => a.id.localeCompare(b.id),
    time: (a, b) => (a.start ?? 999) - (b.start ?? 999) || a.id.localeCompare(b.id),
    trip: (a, b) => (b.minutes ?? -1) - (a.minutes ?? -1) || a.id.localeCompare(b.id),
    attention: (a, b) => URGENCY[a.status] - URGENCY[b.status] || a.id.localeCompare(b.id),
  }[planSort];
  return rows.sort(by);
}

function renderPlan() {
  const all = state.patients;
  const counts = { all: all.length, attention: all.filter(NEEDS).length,
    suggested: all.filter((p) => p.status === "suggested").length, approved: all.filter((p) => p.status === "approved").length };
  $("plan-filters").replaceChildren(
    chip("All", counts.all, planFilter === "all", () => { planFilter = "all"; renderPlan(); }),
    chip("Needs attention", counts.attention, planFilter === "attention", () => { planFilter = "attention"; renderPlan(); }),
    chip("Suggested", counts.suggested, planFilter === "suggested", () => { planFilter = "suggested"; renderPlan(); }),
    chip("Approved", counts.approved, planFilter === "approved", () => { planFilter = "approved"; renderPlan(); }));

  const shown = visiblePatients();
  $("plan-count").textContent = all.length === 0 ? "" : `Showing ${shown.length} of ${plural(all.length, "patient")}.`;
  const rows = shown.map((p) => {
    const ok = p.status === "approved" || p.status === "suggested";
    return h("tr", { class: `${ok ? "" : "bad"} ${p.id === selected ? "sel" : ""}` },
      cell("Patient", h("strong", {}, p.id), h("small", {}, `${dueLabel(p)} · ${p.group} · ${p.vehicle} · ${p.home}`)),
      cell("Status", badge(p.status)),
      cell("Centre / machine", ok ? `${p.centre} / ${p.machine}` : h("span", {}, "—")),
      cell("Session", ok ? p.time : "Contact staff"),
      cell("Round trip", ok ? [mins(p.minutes), h("small", {}, `out ${mins(p.out_minutes)} + back ${mins(p.back_minutes)}`)] : "—"),
      cell("Follow-up call", state.live ? `${p.call} (demo model)` : p.call),
      cell("Actions", h("div", { class: "actions" },
        h("button", { type: "button", class: "btn small", "data-fk": `show-${p.id}`, "aria-label": `Show details and routes for ${p.id}`, onclick: () => select(p.id, true) }, "Routes"),
        ok && can("approve") ? approvalButtonSmall(p) : null,
        can("patients") ? h("button", { type: "button", class: "btn small", "data-fk": `edit-${p.id}`, "aria-label": `Edit patient ${p.id}`, onclick: () => openDialog(p) }, "Edit") : null)));
  });
  if (all.length === 0) {
    rows.push(h("tr", {}, h("td", { class: "none", colspan: 7 }, can("patients")
      ? "No patients yet. Press “Add patient” to enter the first patient code." : "No patients have been entered yet.")));
  } else if (shown.length === 0) {
    rows.push(h("tr", {}, h("td", { class: "none", colspan: 7 }, "No patients match. ",
      h("button", { type: "button", class: "btn small", onclick: clearPlanFilters }, "Clear search and filters"))));
  }
  $("plan").replaceChildren(...rows);

  const n = state.summary.suggested, ok = state.verification.ok;
  const btn = $("approve-all");
  btn.textContent = `Approve all suggestions (${n})`;
  btn.disabled = n === 0 || !ok;
  btn.title = ok ? "" : "Disabled: the independent plan check found a problem";
}

function clearPlanFilters() {
  planFilter = "all"; planQuery = ""; $("plan-search").value = "";
  renderPlan();
}

function approvalButtonSmall(p) {
  const approved = p.status === "approved";
  return h("button", { type: "button", class: "btn small", "data-fk": `approve-${p.id}`,
    "aria-label": `${approved ? "Withdraw approval for" : "Approve"} ${p.id}`,
    onclick: () => (approved ? unapprove(p.id) : approve(p)) }, approved ? "Withdraw" : "Approve");
}

function select(id, goto) {
  selected = id;
  const patient = state.patients.find((q) => q.id === id);
  const city = patient ? patientCity(patient) : null;
  if (city && curatedCities().some((p) => p.name === city)) {
    mapTown = city; mapView = null;   // map, dropdown and card all show this patient
  }
  render();
  if (goto) showView("map", true);
  if ($("methods").hasAttribute("open")) loadCompare();
}

const approve = (p) => act(() => api("POST", "/api/approve",
  { patient: p.id, centre: p.centre, machine: p.machine, start: p.start }));
const unapprove = async (id) => {
  const ok = await ask({ title: `Withdraw approval for ${id}?`,
    message: "The patient goes back to a plain suggestion until staff approve it again. Tell the patient if they were already informed.",
    confirmText: "Withdraw approval" });
  if (ok) act(() => api("POST", "/api/unapprove", { patient: id }));
};

/* ---------------------------------------------------- road reports ---- */

const ROAD_GROUPS = [
  ["blocked", "⛔ Blocked — do not use", (r) => r.status === "blocked"],
  ["unknown", "⚠ Unknown / report too old — do not use until checked",
    (r) => r.status !== "blocked" && !r.trusted],
  ["clear", "✓ Clear — reported open and fresh", (r) => r.trusted],
];
const roadSentence = (r) => {
  const kind = roadKind(r);
  const age = r.reported_at || r.source !== "no report yet"
    ? `reported ${r.hours_old} h ago` : "no report yet";
  const word = kind === "ok" ? "CLEAR" : kind === "blocked" ? "BLOCKED"
    : kind === "unknown" ? "UNKNOWN" : "REPORT TOO OLD";
  const advice = kind === "ok" ? "can be used" : "do not use";
  return `${plainPlace(r.a)} → ${plainPlace(r.b)}: ${word}`
    + (r.water_cm ? `, ${r.water_cm} cm water` : "") + `, ${age} — ${advice}.`;
};
const cityRoads = (town) => state.roads.filter((r) => {
  const pa = placeByName(r.a), pb = placeByName(r.b);
  // Both ends in this city, INCLUDING roads to the city anchor itself
  // when the anchor is a centre (Sahiwal, Dadu) -- village -> Dadu demo
  // centre is exactly the road staff must see. Inter-town roads have an
  // end in another town, so they stay out.
  return pa && pb && townOfPlace(pa) === town && townOfPlace(pb) === town;
});

/** One-tap road report buttons. Marking a road OPEN asks first: patients will be sent along it. */
function quickButtons(r) {
  const send = async (status) => {
    if (status === "open") {
      const ok = await ask({ title: `Mark ${plainPlace(r.a)} → ${plainPlace(r.b)} as clear?`,
        message: "Only do this if someone has seen that the road can be used right now. Patients may be sent along it.",
        confirmText: "Yes, it is clear" });
      if (!ok) return;
    }
    act(() => api("POST", "/api/reports", { a: r.a, b: r.b, status }));
  };
  return h("div", { class: "quick" }, [["open", "Clear"], ["blocked", "Blocked"], ["unknown", "Unknown"]]
    .map(([status, label]) =>
      h("button", { type: "button", class: "btn small", "data-fk": `q-${r.a}-${r.b}-${status}`,
        "aria-label": `Report road ${plainPlace(r.a)} to ${plainPlace(r.b)} as ${label}`, onclick: () => send(status) }, label)));
}

function renderRoads() {
  const q = roadQuery.trim().toLowerCase();
  const town = mapTown || defaultCity();
  // city chips (same four demo cities as the map)
  const cityChips = $("road-city-filters");
  if (cityChips) {
    cityChips.replaceChildren(...curatedCities().map((city) =>
      chip(townLabel(city.name), cityRoads(city.name).length, !roadsAll && town === city.name,
        () => { roadsAll = false; openLocalMap(city.name, true); })));
  }
  const allToggle = $("roads-all");
  if (allToggle) {
    allToggle.checked = roadsAll;
    allToggle.onchange = () => { roadsAll = allToggle.checked; renderRoads(); };
  }
  const base = roadsAll ? state.roads : cityRoads(town);
  const matches = (r) => !q || `${plainPlace(r.a)} ${plainPlace(r.b)} ${r.a} ${r.b} ${r.status}`
    .toLowerCase().includes(q);
  const shown = base.filter(matches);
  $("road-count").textContent = roadsAll
    ? `Showing ${shown.length} of ${plural(state.roads.length, "road")} (all towns — advanced view).`
    : `${townLabel(town)} roads only: ${shown.length} shown. `
      + `${shown.filter((r) => r.trusted).length} clear · `
      + `${shown.filter((r) => r.status === "blocked").length} blocked · `
      + `${shown.filter((r) => r.status !== "blocked" && !r.trusted).length} unknown/too old.`;

  const groups = ROAD_GROUPS.map(([key, label, test]) => {
    const rows = shown.filter(test);
    if (!rows.length) return null;
    return h("section", { class: `road-group ${key}`, "aria-label": label },
      h("h4", {}, `${label} (${rows.length})`),
      h("ul", { class: "road-list" }, rows.map((r) =>
        h("li", { class: `road-row ${roadKind(r)}` },
          h("span", { class: "road-sentence" }, roadSentence(r)),
          can("report") ? quickButtons(r) : null))));
  }).filter(Boolean);
  $("roads").replaceChildren(...(groups.length ? groups
    : [h("p", { class: "hint" }, "No roads match. Try another place name.")]));

  const sel = $("r-road"), keep = sel.value;
  sel.replaceChildren(...base.map((r) =>
    h("option", { value: `${r.a}|${r.b}` }, `${plainPlace(r.a)} → ${plainPlace(r.b)}`)));
  if (keep && [...sel.options].some((o) => o.value === keep)) sel.value = keep;
  const w = state.limits.water_cm;
  $("water-note").textContent = `Water limits: ${Object.entries(w).map(([v, cm]) => `${v} ${cm} cm`).join(", ")}. `
    + "A road deeper than a vehicle's limit is not used for that vehicle, even if clear.";
}

$("report-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const [a, b] = $("r-road").value.split("|");
  const body = { a, b, status: $("r-status").value };
  if ($("r-water").value !== "") body.water_cm = Number($("r-water").value);
  act(() => api("POST", "/api/reports", body));
});

function bindImport(id, path) {
  $(id).addEventListener("change", async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    if (file.size > 2000000) {
      showError("That file is too large (over 2 MB), so nothing was imported.");
      return;
    }
    // Excel/CSV/JSON go to the local program, which checks every row first:
    // nothing is imported if any row is wrong. Works fully offline.
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 32768) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    }
    act(() => api("POST", path, { filename: file.name, content_base64: btoa(binary) }));
  });
}
bindImport("import", "/api/reports/import");
bindImport("import-patients", "/api/patients/import");
bindImport("import-centres", "/api/centres/import");
$("open-map").addEventListener("click", () => showView("map", true));

$("reset").addEventListener("click", async () => {
  if (state.live) {
    const ok = await ask({ title: "Delete ALL saved data?",
      message: "This permanently deletes all patients, road reports, approvals and centre status. A backup copy is kept on the server.",
      typed: "RESET", confirmText: "Delete everything", danger: true });
    if (ok) act(() => api("POST", "/api/reset", { confirm: "RESET" }));
  } else {
    const ok = await ask({ title: "Restore the demo data?",
      message: "This deletes all saved patients, road reports and approvals and restores the fictional demo data.",
      confirmText: "Restore demo data", danger: true });
    if (ok) act(() => api("POST", "/api/reset", {}));
  }
});

/* Export warning: the CSV contains the patient plan. Confirm before it leaves the app. */
for (const id of ["csv", "wf-csv"]) {
  $(id).addEventListener("click", async (e) => {
    e.preventDefault();
    const ok = await ask({ title: "Export the patient plan as CSV?",
      message: (state && state.live
        ? "This file contains patient codes, centres and session times. Store it only in an approved, encrypted location, never share it by personal email or messaging, and delete it when done. The export is recorded in the audit log."
        : "Demo export: fictional patients only. In live mode this file would contain the real patient plan and must be stored securely."),
      confirmText: "Export CSV" });
    if (ok) window.location.href = "/api/plan.csv";
  });
}
$("about-demo").addEventListener("click", () => showTourStep(0));
$("print").addEventListener("click", () => window.print());
$("wf-print").addEventListener("click", () => window.print());
$("wf-due").addEventListener("click", () => { showView("patients", true); });
$("wf-roads").addEventListener("click", () => { showView("roads", true); });
$("wf-plan").addEventListener("click", () => { showView("patients", true); });
$("wf-act").addEventListener("click", () => {
  showView("overview", false);
  $("actnow").scrollIntoView({ behavior: "smooth", block: "start" });
});

/* -------------------------------------------------- 2-minute demo ---- */
/* A simple guided walkthrough: step cards that open the real pages and
   highlight the real controls. No data is changed by the tour itself. */
const TOUR = [
  { view: "overview", target: "workflow", title: "1 · The flood-morning problem",
    text: "Dialysis cannot wait for flood water to go down. Most patients are prescribed treatment 2–3 times a week, so staff follow up every patient every day. These 5 questions are the whole workflow, and the big counts tell the story in seconds." },
  { view: "overview", target: "actnow", title: "2 · Act now: who needs help first",
    text: "This list is in call order. A patient with no safe slot is never sent on an unsafe road — staff arrange referral, relocation or an ambulance. Follow-up calls come next, including patients with no phone." },
  { view: "map", target: "map-box", town: "C1", title: "3 · City diagram: villages left, centres right",
    text: "Sahiwal only, read left to right: patient villages on the left, three demo centres on the right, only direct village-to-centre roads drawn (green clear, red blocked). Pick a patient — only Sahiwal patients are listed — and the blue route plus the Tell the patient card say exactly where to go, when to leave and which road to avoid. Works with NO internet." },
  { view: "map", target: "map-box", town: "V4", title: "4 · Pakpattan: villages, centre and the honest refusal",
    text: "Switch city and only Pakpattan shows — the patient list switches with it. P09 in Malka Hans: the road to the centre is labelled BLOCKED, so the card says do not travel; staff arrange referral or an ambulance. P06 in Bunga Hayat shows the clear route and phone instructions. Village names are real; the diagram is not to scale." },
  { view: "map", target: "map-box", town: "DAD", title: "5 · Dadu, Sindh: the most vulnerable city, inside the app",
    text: "Research scored Dadu as Pakistan's most vulnerable dialysis city (2022 floods, centre reopened after 16 years, long costly travel). It is a full city here: Johi, Mehar, Khairpur Nathan Shah and five more areas, two demo centres, eight fictional patients. D01 in Johi: the direct road to the main centre is BLOCKED, so the planner reroutes to Dadu North and the card says which road not to use. No road connects Dadu to Punjab, so nobody is sent absurdly far; Larkana/Hyderabad are referral only." },
  { view: "roads", target: "view-roads", title: "6 · Roads change, the plan replans",
    text: "Only this city's roads, in plain sentences grouped Blocked, Unknown/too old, then Clear. Press Blocked on a clear road and the whole plan updates at once — approvals that stop being safe are flagged, never silently kept." },
  { view: "patients", target: "view-patients", title: "7 · Staff approve, then phone patients",
    text: "Everything is only a suggestion until staff approve. Approve all lists every placement for checking, then print or export the plan as a paper fallback and phone each patient." },
  { view: "insights", target: "methods", title: "8 · Where the AI is (honestly)",
    text: "A* finds the fastest trusted route, CSP backtracking assigns machines and slots exactly under every safety rule, and small SVC / Random Forest models only prompt follow-up calls and estimate travel time. They are trained on synthetic data and never decide who is treated." },
  { view: "about", target: "view-about", title: "9 · Project overview, limits and hospital adoption",
    text: "The About page explains the whole project in plain words: the problem, how it works, what each AI part decides and never decides, safety and security, honest limits, and how a hospital could adopt it. No planner is 100% guaranteed — credibility is evidence, independent checking, labelled uncertainty, fail-safe refusal and staff approval." },
];
let tourStep = -1;
function showTourStep(i) {
  tourStep = Math.max(0, Math.min(i, TOUR.length - 1));
  const step = TOUR[tourStep];
  showView(step.view, false);
  if (step.town) openLocalMap(step.town);
  document.querySelectorAll(".tour-highlight").forEach((el) => el.classList.remove("tour-highlight"));
  const target = $(step.target);
  if (target) {
    target.classList.add("tour-highlight");
    target.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  $("demo-tour").hidden = false;
  $("tour-progress").textContent = `2-minute demo · step ${tourStep + 1} of ${TOUR.length}`;
  $("tour-title").textContent = step.title;
  $("tour-text").textContent = step.text;
  $("tour-back").disabled = tourStep === 0;
  $("tour-next").textContent = tourStep === TOUR.length - 1 ? "Finish" : "Next";
}
function endTour() {
  openLocalMap(defaultCity());
  tourStep = -1;
  $("demo-tour").hidden = true;
  document.querySelectorAll(".tour-highlight").forEach((el) => el.classList.remove("tour-highlight"));
  showView("overview", true);
}
$("demo-start").addEventListener("click", () => showTourStep(0));
$("tour-back").addEventListener("click", () => showTourStep(tourStep - 1));
$("tour-next").addEventListener("click", () => (tourStep >= TOUR.length - 1 ? endTour() : showTourStep(tourStep + 1)));
$("tour-exit").addEventListener("click", endTour);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && tourStep >= 0) endTour(); });
$("wf-approve").addEventListener("click", () => {
  showView("patients", false);
  const btn = $("approve-all");
  btn.scrollIntoView({ behavior: "smooth", block: "center" });
  if (!btn.disabled) btn.focus({ preventScroll: true });
});

$("approve-all").addEventListener("click", async () => {
  const todo = state.patients.filter((p) => p.status === "suggested");
  const ok = await ask({ title: `Approve ${plural(todo.length, "suggestion")}?`,
    message: "You approve exactly the placements below. Check them before you confirm; then tell each patient.",
    items: todo.map((p) => `${p.id}: ${p.centre} / ${p.machine}, ${p.time}, round trip ${mins(p.minutes)}`),
    confirmText: `Approve ${todo.length}` });
  if (ok) act(() => api("POST", "/api/approve-all", { plan_id: state.plan_id }));
});

$("plan-search").addEventListener("input", (e) => { planQuery = e.target.value; renderPlan(); });
$("plan-sort").addEventListener("change", (e) => { planSort = e.target.value; renderPlan(); });
$("road-search").addEventListener("input", (e) => { roadQuery = e.target.value; renderRoads(); });
setupMapControls();

$("pick").addEventListener("change", (event) => select(event.target.value));

/* --------------------------------------------------- patient dialog ---- */

const FIELD_INPUT = { id: "f-id", home: "f-home", group: "f-group", vehicle: "f-vehicle",
                      due_day: "f-due", phone: "f-phone", early_ok: "f-early",
                      address: "f-address", landmark: "f-landmark",
                      phone_number: "f-phone-number", schedule: "f-schedule" };

function clearFormErrors() {
  $("form-error").hidden = true;
  $("form-error").textContent = "";
  for (const [field, inputId] of Object.entries(FIELD_INPUT)) {
    $(`err-${field}`).textContent = "";
    $(inputId).removeAttribute("aria-invalid");
  }
}

function openDialog(patient) {
  editing = patient ? patient.id : null;
  clearFormErrors();
  $("dlg-title").textContent = patient ? `Edit patient ${patient.id}` : "Add patient";
  $("f-home").replaceChildren(...state.villages.map((v) => h("option", { value: v }, placeLabel(v))));
  $("f-id").value = patient ? patient.id : nextId();
  $("f-id").readOnly = Boolean(patient);
  $("f-home").value = patient ? patient.home : state.villages[0];
  $("f-group").value = patient ? patient.group : "general";
  $("f-vehicle").value = patient ? patient.vehicle : "car";
  $("f-due").value = patient ? String(patient.due_day) : "0";
  $("f-phone").value = patient ? patient.phone : "yes";
  $("f-early").checked = patient ? patient.early_ok : false;
  $("f-address").value = patient ? (patient.address || "") : "";
  $("f-landmark").value = patient ? (patient.landmark || "") : "";
  $("f-phone-number").value = patient ? (patient.phone_number || "") : "";
  $("f-schedule").value = patient ? (patient.schedule || "") : "";
  const del = $("f-delete");
  del.hidden = !patient;
  del.textContent = "Delete patient";
  $("patient-dialog").showModal();
  (patient ? $("f-home") : $("f-id")).focus();
}

function nextId() {
  const used = new Set(state.patients.map((p) => p.id));
  for (let i = 1; i < 10000; i++) { const id = `P${pad(i)}`; if (!used.has(id)) return id; }
  return "P01";
}

function showFormErrors(err) {
  $("form-error").hidden = false;
  $("form-error").textContent = err.message;
  let first = null;
  for (const [field, message] of Object.entries(err.fields)) {
    const inputId = FIELD_INPUT[field];
    if (!inputId) { $("form-error").textContent += ` ${message}`; continue; }
    $(`err-${field}`).textContent = message;
    $(inputId).setAttribute("aria-invalid", "true");
    first = first || $(inputId);
  }
  if (first) first.focus();
}

$("add").addEventListener("click", () => openDialog(null));
$("f-cancel").addEventListener("click", () => $("patient-dialog").close());

$("patient-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearFormErrors();
  const body = {
    id: $("f-id").value.trim().toUpperCase(), home: $("f-home").value,
    group: $("f-group").value, vehicle: $("f-vehicle").value,
    due_day: Number($("f-due").value), phone: $("f-phone").value,
    early_ok: $("f-early").checked,
    address: $("f-address").value.trim(), landmark: $("f-landmark").value.trim(),
    phone_number: $("f-phone-number").value.trim(), schedule: $("f-schedule").value.trim(),
  };
  document.body.setAttribute("aria-busy", "true");
  try {
    const data = editing ? await api("PUT", `/api/patients/${editing}`, body)
                         : await api("POST", "/api/patients", body);
    state = data.state;
    selected = body.id;
    $("patient-dialog").close();
    render();
    toast(data.message);
  } catch (err) {
    showFormErrors(err);
  } finally {
    document.body.removeAttribute("aria-busy");
  }
});

$("f-delete").addEventListener("click", async (event) => {
  const id = editing;
  const ok = await ask({ title: `Delete patient ${id}?`,
    message: "The patient and any approval for them are removed from the plan. This cannot be undone.",
    confirmText: "Delete patient", danger: true });
  if (!ok) return;
  $("patient-dialog").close();
  await act(() => api("DELETE", `/api/patients/${id}`, {}));
});

/* ------------------------------------------------ methods comparison ---- */

function table(headers, rows) {
  return h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, headers.map((t) => h("th", { scope: "col" }, t)))),
    h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c) => h("td", {}, c)))))));
}

let compareToken = 0;
async function loadCompare() {
  const body = $("methods-body"), token = ++compareToken;
  try {
    const data = await api("GET", `/api/compare?patient=${encodeURIComponent(selected || "")}`);
    if (token !== compareToken) return;           // a newer request replaced this one
    const names = { astar: "A*", ucs: "Uniform cost", greedy: "Greedy best-first" };
    const r = data.routing.rows, a = r.find((x) => x.method === "astar"), g = r.find((x) => x.method === "greedy");
    const verdict = a.minutes === null ? "No trusted route exists for this trip."
      : g.minutes > a.minutes + 0.05 ? "Here greedy found a LONGER route: it ignores the cost already paid."
      : "Here all three agree. That does not mean greedy is optimal in general.";
    const s = data.scheduling, m = data.models;
    body.replaceChildren(h("div", { class: "cmp" },
      h("h3", {}, "Route search"),
      h("p", { class: "note" }, "In plain words: A* and uniform-cost guarantee the fastest trusted route; greedy is quicker to decide but can choose a longer road."),
      h("p", { class: "note" }, data.routing.label),
      table(["Method", "Route", "Minutes", "Nodes opened", "Cheapest guaranteed?"],
        r.map((x) => [names[x.method], x.path ? arrow(x.path) : "no route", x.minutes === null ? "—" : x.minutes, x.expanded, x.guaranteed_cheapest ? "yes" : "no"])),
      h("p", { class: "note" }, verdict),
      h("h3", {}, "Scheduling"),
      h("p", { class: "note" }, "In plain words: CSP backtracking checks assignments exactly against every safety rule; the genetic algorithm tries many plans fast, without guaranteeing the best."),
      table(["Method", "Placed", "Total travel (min)", "Time (s)", "Note"],
        s.rows.map((x) => [x.method, `${x.placed} of ${s.patients}`, x.total_minutes, x.seconds, x.note])),
      h("p", { class: "note" }, `${s.note} Backtracking is exact but its work grows very quickly with more patients; the genetic algorithm is faster but not guaranteed optimal.`),
      h("h3", {}, "Machine-learning models (synthetic demo data only)"),
      h("p", { class: "note" }, "In plain words: the SVC only prompts a follow-up call and the Random Forest only estimates travel time. Neither decides who is treated."),
      table(["Model", "Scores on held-out synthetic rows"], [
        ["SVC follow-up call (Yes/No)", `accuracy ${m.classifier.accuracy.toFixed(2)}, precision ${m.classifier.precision.toFixed(2)}, recall ${m.classifier.recall.toFixed(2)} (${m.classifier.test_rows} test rows; confusion matrix rows actual No/Yes: ${JSON.stringify(m.classifier.matrix)})`],
        ["Random Forest travel time", `MAE ${m.regressor.MAE.toFixed(2)} min, RMSE ${m.regressor.RMSE.toFixed(2)} min, R² ${m.regressor.R2.toFixed(2)} (${m.regressor.test_rows} test rows)`]]),
      h("p", { class: "note" }, "The training labels and minutes come from invented formulas, so these scores only show that each model re-learned its formula. They say nothing about real patients, real roads or real accuracy.")));
  } catch (err) {
    if (token === compareToken) body.textContent = err.message;
  }
}

$("methods").addEventListener("toggle", () => {
  if ($("methods").hasAttribute("open")) { $("methods-body").textContent = "Loading comparison…"; loadCompare(); }
});

/* ------------------------------------------- V2 simulated results ---- */

const f1 = (x) => (x == null ? "n/a" : x.toFixed(1));
const ci = (m) => `${f1(m.mean)} ± ${f1(m.ci_high - m.mean)}`;
const LABELS = { A: "A  trust open reports", B: "B  max report age at planning", D: "D  max report age at departure",
  C20: "C  reliability-aware (strict)", C30: "C  reliability-aware (middle)", Cmax: "C  reliability-aware (max coverage)",
  O: "Oracle (knows the truth, benchmark only)" };

async function loadResults() {
  const body = $("results-body");
  try {
    const d = await api("GET", "/api/results");
    const e3 = d.e3_policies, info = d.run_info || {};
    const parts = [h("p", { class: "hint" },
      `Run ${d.run}: ${e3.seeds.length} test scenarios (seeds ${e3.seeds[0]}–${e3.seeds[e3.seeds.length - 1]}). Values are mean ± 95% confidence interval across scenarios.`)];
    parts.push(table(["Policy", "Placed % of eligible", "Failed trips % of placed", "Safe placements %", "Mean trip min"],
      Object.entries(e3.summary).map(([n, m]) => [LABELS[n] || n, ci(m.coverage), ci(m.failed_rate), ci(m.success_coverage), ci(m.mean_minutes)])));
    parts.push(h("h3", {}, "Paired differences in safe placements % (same scenarios)"));
    parts.push(table(["Comparison", "Mean difference", "95% CI"],
      Object.entries(e3.paired).map(([k, v]) => [k, f1(v.success_coverage.mean), `${f1(v.success_coverage.ci_low)} to ${f1(v.success_coverage.ci_high)}`])));
    if (d.e2_search) {
      const t = d.e2_search.table;
      parts.push(h("h3", {}, "Route search comparison (A*, uniform cost, greedy)"));
      parts.push(table(["Method", "Mean route cost", "Nodes opened", "Time ms"],
        Object.entries(t).map(([k, v]) => [k, f1(v.mean_cost), f1(v.mean_expanded), v.mean_ms.toFixed(3)])));
      parts.push(h("p", { class: "hint" }, `A* cost differed from uniform cost in ${d.e2_search.astar_cost_mismatches} of ${d.e2_search.pairs} pairs; greedy was worse in ${d.e2_search.greedy_suboptimal_pairs}.`));
    }
    parts.push(h("p", { class: "hint" }, `Code hash ${info.code_hash || "unknown"}. Policy D places nobody because reports are older than its limit at departure; this is a structural result, not a bug. Details and limits are in the README.`));
    body.replaceChildren(...parts);
  } catch (err) {
    body.textContent = err.message;
  }
}
$("results").addEventListener("toggle", () => {
  if ($("results").hasAttribute("open")) { $("results-body").textContent = "Loading…"; loadResults(); }
});

/* ------------------------------------------------------- audit log ---- */

async function loadAudit() {
  const body = $("audit-body");
  try {
    const d = await api("GET", "/api/audit");
    body.replaceChildren(
      h("p", { class: d.intact ? "" : "bad-text" }, (d.intact ? "Chain intact: " : "PROBLEM: ") + d.message),
      h("div", { class: "table-wrap" }, h("table", { class: "audit" },
        h("thead", {}, h("tr", {}, ["Time", "User", "Role", "Action", "Target", "Detail", "From"].map((t) => h("th", { scope: "col" }, t)))),
        h("tbody", {}, d.records.map((r) => h("tr", {}, [when(r.time), r.user, r.role, r.action, r.target, r.detail, r.ip].map((c) => h("td", {}, c))))))));
  } catch (err) {
    body.textContent = err.message;
  }
}
$("audit").addEventListener("toggle", () => {
  if ($("audit").hasAttribute("open")) { $("audit-body").textContent = "Loading…"; loadAudit(); }
});

boot();
