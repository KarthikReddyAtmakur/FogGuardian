import {
  $,
  view,
  heading,
  state,
  demo,
  api,
  esc,
  btn,
  link,
  icon,
  actions,
  toast,
  t,
  setJourney,
  icons,
  download,
  go,
  routes,
} from "./core.js";
import { planner } from "./planner.js";
import { dashboard, clearDashboard } from "./dashboard.js";
import { assistant } from "./assistant.js";
import { monitoring, history, inbox, family } from "./trips.js";
import { access } from "./access.js";
import { invite, overview, profile, renderFavourites } from "./member.js";
import { auth, exchange, guest, logout, endSession } from "./auth.js";
const features = [
  [
    "route",
    "Route forecasts",
    "Check the weather when you expect to reach each stretch of road.",
  ],
  [
    "sunrise",
    "Departure windows",
    "Compare the next few hours against your arrival deadline.",
  ],
  [
    "radar",
    "Weather monitoring",
    "Get an update when visibility changes along your route.",
  ],
  [
    "map",
    "Fog risk map",
    "Open any coloured section to see the forecast behind it.",
  ],
  [
    "sparkles",
    "Travel assistant",
    "Ask why a stretch rates high or what a delay would change.",
  ],
  [
    "users",
    "Family check-ins",
    "Practise departure and arrival reminders with simulated contacts.",
  ],
  [
    "languages",
    "Local languages",
    "Read core guidance in English, Hindi or Telugu.",
  ],
  [
    "chart-no-axes-combined",
    "Fog exposure",
    "See how much of your route crosses high or critical risk areas.",
  ],
];
$(".features").innerHTML = features
  .map(
    ([i, title, copy], n) =>
      `<article class="panel"><span class="tile ${["", "amber", "mint", "violet"][n % 4]}">${icon(i)}</span><h3>${title}</h3><p>${copy}</p></article>`,
  )
  .join("");
$("#timeline").innerHTML = [
  "Plan your journey",
  "Analyse route weather",
  "Compare departure options",
  "Receive proactive updates",
]
  .map(
    (title, i) =>
      `<div><span class="cap">0${i + 1}</span><h3>${title}</h3></div>`,
  )
  .join("");
$("#tech").innerHTML = Object.entries({
  "Amplify Hosting & Cognito":
    "Amplify serves static files. Cognito handles account verification, sign-in and recovery.",
  "API Gateway & Lambda":
    "API Gateway validates Cognito access tokens. Lambda runs the same FastAPI routes you can run locally.",
  "DynamoDB & Secrets Manager":
    "DynamoDB stores per-user journeys. Only the backend retrieves external provider keys.",
  "EventBridge Scheduler & SNS":
    "A recurring schedule runs a Lambda worker. SNS can publish to an approved single-user topic. AWS Lambda Powertools records processed work.",
  "IAM & CloudWatch":
    "Scoped roles limit service access. CloudWatch stores operational logs and metrics.",
  "Google Gemini & optional Amazon Bedrock":
    "Gemini is an external service. It chooses structured tools, while Python calculates every risk level. Bedrock is disabled by default.",
})
  .map(([k, v]) => `<details><summary>${k}</summary><p>${v}</p></details>`)
  .join("");
$("#save-note").onclick = () => download("feedback.txt", $("#feedback").value);
function motion() {
  document.body.classList.toggle(
    "still",
    localStorage.motion === "off" ||
      matchMedia("(prefers-reduced-motion:reduce)").matches,
  );
  $(".motion").textContent =
    localStorage.motion === "off" ? "Enable effects" : "Pause effects";
}
actions.motion = $(".motion").onclick = () => {
  localStorage.motion = localStorage.motion === "off" ? "on" : "off";
  motion();
  if (state.page === "settings") settings();
};
motion();
new IntersectionObserver((entries) =>
  document.body.classList.toggle("paused", !entries[0].isIntersecting),
).observe($(".hero"));
const reveal = new IntersectionObserver((entries) =>
  entries.forEach((e) => {
    if (e.isIntersecting && !document.body.classList.contains("still")) {
      e.target.animate(
        [
          { opacity: 0, transform: "translateY(12px)" },
          { opacity: 1, transform: "none" },
        ],
        { duration: 440 },
      );
      reveal.unobserve(e.target);
    }
  }),
);
document
  .querySelectorAll(".features article,#timeline>div")
  .forEach((e) => reveal.observe(e));
const pages = {
  overview: ["Dashboard", "layout-dashboard", overview],
  planner: ["Plan journey", "route", planner],
  dashboard: ["Journey results", "map", dashboard],
  assistant: ["Assistant", "sparkles", assistant],
  monitoring: ["Monitoring", "radar", monitoring],
  notifications: ["Notifications", "bell", inbox],
  history: ["History", "history", history],
  favourites: ["Favourites", "heart", renderFavourites],
  profile: ["Profile", "circle-user-round", profile],
  family: ["Family check-ins", "users", family],
  settings: ["Settings", "settings", settings],
};
function settings() {
  const c = state.config;
  view.innerHTML =
    heading("Settings", "English is used for untranslated details.") +
    `<div class="panel"><h3>Operating mode</h3><p>${auth.domain ? "Hosted · Cognito" : "Local · SQLite · Private browser session"}</p><p>Live routing ${c.live ? "configured" : "unavailable"} · weather by Open-Meteo · ${esc(c.ai)} ${esc(c.model || "")} ${c.configured ? "configured" : "unavailable"}. Configuration does not guarantee access.</p>
 <div class="actions">${(auth.domain ? btn("Sign out", "logout") : "") + btn(demo() ? "Exit demo" : "Explore interactive demo", "switch", "")}${btn($(".motion").textContent, "motion")}${auth.domain ? "" : link("Sign in", "login") + link("Register", "register")}${link("Privacy", "privacy")}</div></div>`;
}
const authPages = [
  "login",
  "register",
  "forgot-password",
  "reset-password",
  "verify",
  "first-login",
  "change-password",
  "add-email",
];
const reverse = Object.fromEntries(
  Object.entries(routes).map(([k, v]) => [v, k]),
);
function readPath() {
  const part = location.pathname.replaceAll("/", "");
  return Object.hasOwn(reverse, part) ? reverse[part] : part;
}
function header() {
  const signed = !!auth.token;
  $("header nav").innerHTML = signed
    ? '<a href="/">Home</a><a href="/plan">Plan Journey</a><a href="/dashboard">Dashboard</a><a href="/history">My Journeys</a><a href="/favourites">Favourites</a><a href="/profile">Profile</a>'
    : '<a href="/">Home</a><a href="/plan">Plan Journey</a><a href="/how-it-works">How It Works</a><a href="/about">About</a><a href="/login">Sign In</a>';
  const cta = $("header .btn");
  cta.textContent = signed ? "Sign Out" : "Create Account";
  cta.href = signed ? "/" : "/register";
  if (signed) cta.dataset.act = "logout";
  else delete cta.dataset.act;
}
actions.share = async () => {
  const url = "https://main.d2joak1ogp9890.amplifyapp.com/";
  if (navigator.share) await navigator.share({ title: "FogGuardian", url });
  else {
    await navigator.clipboard.writeText(url);
    toast("Website link copied");
  }
};
actions.logout = logout;
function switchTo(mode) {
  if (mode !== state.mode) {
    state.mode = mode;
    lastAlert = undefined;
    $(".bell").classList.remove("unread");
    $("#toast").classList.remove("show");
    state.explanation = null;
    state.journey = null;
    state.messages = [];
    state.trip = null;
  }
}
actions.switch = () => {
  if (!demo()) {
    go("demo");
    return;
  }
  switchTo("live");
  go("planner");
};
const needs = ["dashboard", "assistant", "monitoring", "family"];
function toggle(el, open) {
  el.classList.toggle("open", open);
  document
    .querySelectorAll(".menu")
    .forEach((b) => b.setAttribute("aria-expanded", String(open)));
}
function closeMenus() {
  toggle($("aside"), false);
  toggle($("header nav"), false);
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeMenus();
});
document.addEventListener("click", async (e) => {
  if (e.target.closest(".menu")) {
    const el = e.target.closest("header") ? $("header nav") : $("aside");
    toggle(el, !el.classList.contains("open"));
    return;
  }
  closeMenus();
  const a = e.target.closest("a");
  if (
    a &&
    !a.target &&
    !a.dataset.act &&
    a.origin === location.origin &&
    !e.metaKey &&
    !e.ctrlKey &&
    !e.shiftKey &&
    !e.altKey
  ) {
    e.preventDefault();
    const path = a.pathname.slice(1),
      page =
        a.hash.slice(1) ||
        (Object.hasOwn(reverse, path) ? reverse[path] : path);
    if (page === "planner" && a.pathname === "/plan" && !a.hash)
      switchTo("live");
    go(page);
    return;
  }
  const b = e.target.closest("[data-act]");
  if (b) e.preventDefault();
  if (!b || b.disabled) return;
  b.disabled = true;
  try {
    await actions[b.dataset.act](b.dataset.id);
    icons();
    refreshBell();
  } catch (err) {
    toast(err.message);
  } finally {
    b.disabled = false;
  }
});
$("#language").onchange = (e) => {
  state.lang = localStorage.lang = e.target.value;
  navigate();
};
let lastAlert;
async function refreshBell() {
  if ($("#workspace").hidden || (auth.domain && !auth.token)) return;
  try {
    const events = await api("notifications");
    $(".bell").classList.toggle(
      "unread",
      events.some((e) => !e.read),
    );
    if (
      lastAlert !== undefined &&
      events[0] &&
      !events[0].read &&
      events[0].id !== lastAlert
    )
      toast(t(events[0].type));
    lastAlert = events[0]?.id || "";
  } catch {
    /* offline status is shown on the next explicit action */
  }
}
setInterval(() => {
  if (!document.hidden) refreshBell();
}, 30000);
async function navigate() {
  const pageId = (state.pageId = Symbol());
  clearDashboard();
  closeMenus();
  window.speechSynthesis?.cancel();
  let page = location.hash.slice(1) || readPath();
  if (location.hash) {
    go(page, true);
    return;
  }
  if (auth.token && auth.until <= Date.now()) {
    endSession(true);
    return;
  }
  if (
    !Object.hasOwn(pages, page) &&
    !authPages.includes(page) &&
    ![
      "home",
      "demo",
      "features",
      "steps",
      "technology",
      "about",
      "privacy",
      "content",
    ].includes(page)
  )
    page = "home";
  if (["planner", "overview", "favourites", "profile"].includes(page))
    switchTo("live");
  if (
    window.history.state?.mode === "demo" &&
    [
      "dashboard",
      "assistant",
      "monitoring",
      "history",
      "family",
      "notifications",
      "settings",
    ].includes(page)
  )
    switchTo("demo");
  header();
  state.page = page;
  document.title =
    page === "home"
      ? "FogGuardian · Winter Travel Intelligence"
      : (page === "dashboard"
          ? "Journey results"
          : page === "overview"
            ? "Dashboard"
            : page.charAt(0).toUpperCase() +
              page.slice(1).replaceAll("-", " ")) + " · FogGuardian";
  const account = authPages.includes(page);
  $("#workspace").classList.toggle("account-mode", account);
  $(".bell").hidden = guest();
  $("#view").replaceChildren();
  const landing = [
    "home",
    "features",
    "steps",
    "technology",
    "about",
    "privacy",
    "content",
  ].includes(page);
  $("#site").hidden = !landing;
  $("#workspace").hidden = landing;
  if (landing) {
    switchTo("live");
    document
      .querySelectorAll("header nav a")
      .forEach((a) =>
        a.classList.toggle("active", a.pathname === location.pathname),
      );
    if (page === "privacy") $("#privacy").open = true;
    if (page === "home") window.scrollTo({ top: 0, behavior: "instant" });
    else document.getElementById(page).scrollIntoView();
    return;
  }
  window.scrollTo({ top: 0, behavior: "instant" });
  if (page === "demo") {
    switchTo("demo");
    page = "planner";
  }
  if (account) {
    if (guest() && ["change-password", "add-email"].includes(page)) {
      go("login", true);
      return;
    }
    if (
      auth.token &&
      !["change-password", "add-email", "verify"].includes(page)
    ) {
      go("overview", true);
      return;
    }
    access(page);
    view.focus({ preventScroll: true });
    return;
  }
  $("#language").value = state.lang;
  $("#safety").textContent = t(
    "Forecasts are uncertain. Check official advisories and road conditions. Use only when safely stopped.",
  );
  $("aside").innerHTML =
    $(".brand").outerHTML +
    `<button class="menu mobile quiet" aria-label="Close navigation">${icon("x")}</button><nav aria-label="App">${Object.entries(
      pages,
    )
      .filter(([key]) => key !== "dashboard" || state.journey)
      .map(
        ([key, [label, i]]) =>
          `<a href="#${key}" class="${key === page ? "active" : ""}">${icon(i)} ${t(label)}</a>`,
      )
      .join(
        "",
      )}${guest() ? '<a href="/login">Sign In</a><a href="/register">Create Free Account</a>' : auth.token ? '<button class="quiet" data-act="logout">Sign Out</button>' : ""}</nav><div class="card">${demo() ? "Simulated data" : "Journey forecasts"}<a href="#settings">Change settings →</a><a href="#home">Back to home</a></div>`;
  $("#exit-demo").hidden = !demo();
  $("#mode").textContent = demo()
    ? "Demo Mode — Simulated Data"
    : "Journey planner · India";
  view.innerHTML =
    '<div class="panel loading" role="status"><img src="assets/logo.svg" alt="">Loading journey…</div>';
  icons();
  try {
    if (guest() && !["planner", "dashboard"].includes(page)) {
      auth.target = ["overview", "history", "profile", "favourites"].includes(
        page,
      )
        ? page
        : "overview";
      return invite();
    }
    state.config = await api("config");
    if (!demo() && !state.config.live)
      $("#mode").textContent = "Live services unavailable";
    if (needs.includes(page)) {
      const id = !guest() && sessionStorage[state.mode];
      if (id) {
        try {
          setJourney(await api("journeys/" + encodeURIComponent(id)));
        } catch {
          if (pageId !== state.pageId) return;
          setJourney(null);
        }
      }
      if (!state.journey) {
        view.innerHTML =
          heading("Plan a journey first") +
          link("Plan journey", "planner", "") +
          " " +
          link("History", "history");
        return;
      }
    }
    await (Object.hasOwn(pages, page) ? pages[page][2] : planner)();
    refreshBell();
  } catch (e) {
    if (pageId !== state.pageId) return;
    view.innerHTML =
      heading("Unable to load this view", e.message) +
      btn("Try again", "retry") +
      " " +
      link("Settings", "settings");
  } finally {
    icons();
    view.focus({ preventScroll: true });
  }
}
actions.retry = navigate;
icons();
exchange()
  .catch((e) => toast(e.message))
  .finally(() => {
    window.addEventListener("hashchange", () => {
      if (location.hash) navigate();
    });
    window.addEventListener("popstate", () => {
      if (!location.hash) navigate();
    });
    window.addEventListener("fgroute", navigate);
    navigate();
  });
