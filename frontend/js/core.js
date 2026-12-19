import { auth, guest, endSession } from "./auth.js";
import { words } from "./i18n.js";
export const $ = (selector) => document.querySelector(selector);
export const view = $("#view");
export const state = {
  mode: "live",
  lang: localStorage.lang || "en",
  journey: null,
  config: {},
  messages: [],
  trip: null,
};
export const t = (word) =>
  words[word]?.[state.lang === "hi" ? 1 : 0] && state.lang !== "en"
    ? words[word][state.lang === "hi" ? 1 : 0]
    : word;
// Escape every external string before using it inside a template.
export const esc = (value) =>
  String(value ?? "—").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export const icon = (name) =>
  `<i aria-hidden="true" data-lucide="${name}"></i>`;
export const icons = () => window.lucide.createIcons();
export const btn = (label, action, type = "outline", symbol = "") =>
  `<button type="button" class="btn small ${type}" data-act="${action}">${symbol ? icon(symbol) : ""}${esc(t(label))}</button>`;
export const link = (label, page, style = "outline") =>
  `<a class="btn small ${style}" href="#${page}">${esc(t(label))}</a>`;
export const heading = (title, desc = "") =>
  `<div class="heading"><h1>${esc(t(title))}</h1><p>${esc(desc)}</p></div>`;
export const fmt = (sec, date = false) =>
  sec
    ? new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "numeric",
        minute: "2-digit",
        hour12: true,
        ...(date ? { day: "numeric", month: "short" } : {}),
      })
        .format(new Date(sec * 1000))
        .replace(/am|pm/g, (s) => s.toUpperCase())
    : "—";
export const local = (sec) =>
  new Date((sec + 19800) * 1000).toISOString().slice(0, 16);
export const risk = (name) =>
  `<span class="risk ${name.split(" ")[0]}">${esc(t(name))}</span>`;
export const routeName = (j) => `${j.plan.source} → ${j.plan.destination}`;
export const vis = (v) =>
  v == null ? t("Unknown") : `${v.toLocaleString("en-IN")} m`;
export const demo = () => state.mode === "demo";
export const actions = {};
export function toast(text) {
  const box = $("#toast");
  box.textContent = text;
  box.classList.add("show");
  clearTimeout(state.notice);
  state.notice = setTimeout(() => box.classList.remove("show"), 5000);
}
export const routes = {
  home: "",
  planner: "plan",
  dashboard: "journey",
  overview: "dashboard",
  steps: "how-it-works",
};
export const routeNameFor = (page) =>
  Object.hasOwn(routes, page) ? routes[page] : page;
export function go(page, replace = false) {
  if (page === "planner" && demo()) page = "demo";
  const href = "/" + routeNameFor(page);
  window.history[replace ? "replaceState" : "pushState"](
    { mode: page === "demo" ? "demo" : state.mode },
    "",
    href,
  );
  window.dispatchEvent(new Event("fgroute"));
}
function randomKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
}
function publicBody(path, body) {
  const day = Math.floor(Date.now() / 86400000);
  if (localStorage.fgDay !== String(day)) {
    localStorage.fgVisitor = randomKey();
    localStorage.fgDay = day;
  }
  const base = {
    session: (sessionStorage.fgGuest ||= randomKey()),
    visitor: (localStorage.fgVisitor ||= randomKey()),
  };
  if (path === "demo/scenarios") return { ...base, action: "scenarios" };
  if (path.startsWith("locations/search?"))
    return {
      ...base,
      action: "search",
      q: new URLSearchParams(path.split("?")[1]).get("q"),
    };
  if (path === "journeys/analyse")
    return {
      ...base,
      action: "analyse",
      plan: body,
      consent: !!$("#explain")?.checked,
    };
  if (path === "assistant/chat" && body.summary)
    return { ...base, action: "explain", journey: body.id, consent: true };
  if (path === "discard")
    return { ...base, action: "discard", journey: body.id };
  throw Error("Sign in to use this feature.");
}
export async function api(path, body, method = body ? "POST" : "GET") {
  if (auth.token && auth.until <= Date.now()) {
    endSession(true);
    throw Error("Session expired.");
  }
  if (guest()) {
    if (path === "config")
      return {
        cloud: true,
        live: true,
        configured: true,
        scheduler: false,
        email: false,
      };
    body = publicBody(path, body);
    path = "guest";
    method = "POST";
  }
  const pageId = state.pageId;
  const headers = { "X-Mode": state.mode };
  if (body) headers["Content-Type"] = "application/json";
  if (auth.token) headers.Authorization = "Bearer " + auth.token;
  let r;
  try {
    r = await fetch(auth.api + "/api/v1/" + path, {
      method,
      credentials: auth.domain ? "omit" : "include",
      body: body ? JSON.stringify(body) : undefined,
      headers,
      signal: AbortSignal.timeout(40000),
    });
  } catch {
    throw Error(
      "Unable to reach FogGuardian. Check your connection and retry.",
    );
  }
  if (r.status === 401) {
    if (auth.token) endSession(true);
    throw Error("Sign in to continue.");
  }
  const data = await r.json();
  if (pageId !== state.pageId) throw Error("View changed");
  if (!r.ok) throw Error(data.detail || "Request failed");
  return data;
}
export function setJourney(j) {
  if (j?.id !== state.journey?.id) state.messages = [];
  state.journey = j;
  if (guest()) return;
  if (j) sessionStorage[state.mode] = j.id;
  else delete sessionStorage[state.mode];
}
export const path = () => "journeys/" + state.journey.id;
export function download(name, text) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
