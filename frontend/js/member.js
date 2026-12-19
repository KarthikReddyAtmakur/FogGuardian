import {
  state,
  api,
  $,
  view,
  actions,
  link,
  btn,
  icon,
  esc,
  heading,
  fmt,
  toast,
  routeName,
  go,
} from "./core.js";
import { auth, guest } from "./auth.js";

export function invite() {
  view.innerHTML = `<section class="panel invitation"><span class="tile">${icon("bookmark")}</span><h1>Keep your journeys together</h1><p>Sign in to save routes, revisit your trips and personalise your workspace. You can still plan a live journey without an account.</p><div class="actions">${link("Create Free Account", "register", "")}${link("Sign In", "login")}${link("Continue as Guest", state.journey ? "dashboard" : "planner", "quiet")}</div></section>`;
}
const avatar = (name) =>
  `<span class="avatar">${esc(
    name
      .split(/\s+/)
      .slice(0, 2)
      .map((v) => Array.from(v)[0])
      .join("")
      .toUpperCase(),
  )}</span>`;
const display = (p) => p.name || auth.user?.name || "Traveller";
const section = (title, items, blank) =>
  `<section class="panel"><h2>${title}</h2>${items.join("") || `<div class="blank">${icon("map-pinned")}<p>${blank}</p>${link("Plan New Journey", "planner")}</div>`}</section>`;
const tripCard = (j) =>
  `<article class="saved-row"><div><strong>${esc(routeName(j))}</strong><small>${fmt(Date.parse(j.plan.departure) / 1000, true)} IST · ${esc(j.risk)}</small></div><button class="quiet" data-act="open" data-id="${esc(j.id)}">View ${icon("arrow-up-right")}</button></article>`;
function favourites(rows) {
  actions.replan = (id) => {
    state.trip = rows.find((j) => j.id === id).plan;
    go("planner");
  };
  actions.removeFavourite = async (id) => {
    await api("favourites/" + id, null, "DELETE");
    await renderFavourites();
  };
  return section(
    "Favourite routes",
    rows.map(
      (j) =>
        `<article class="saved-row"><strong>${esc(routeName(j))}</strong><div class="actions"><button class="quiet" data-act="replan" data-id="${esc(j.id)}">Plan again</button><button class="quiet" data-act="removeFavourite" data-id="${esc(j.id)}">Remove</button></div></article>`,
    ),
    "Choose Save favourite on a live journey to keep a route here.",
  );
}
export async function renderFavourites() {
  const rows = await api("favourites");
  view.innerHTML =
    heading("Favourites", "Plan a fresh departure with your saved locations.") +
    favourites(rows);
}
export async function overview() {
  const [p, rows, favs] = await Promise.all([
    api("profile"),
    api("journeys"),
    api("favourites"),
  ]);
  const name = display(p),
    hour = new Date(Date.now() + 19800000).getUTCHours();
  view.innerHTML = `<section class="welcome panel"><div class="row">${avatar(name)}<div><h1>Good ${hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening"}, ${esc(name.split(" ")[0])}!</h1><p>Where would you like to travel today?</p></div></div>
 <div class="actions">${link("Plan New Journey", "planner", "")}${link("Account settings", "profile")}</div></section>
 <div class="member-grid"><div>${section("Recent journeys", rows.slice(0, 3).map(tripCard), "Your saved journeys will appear here.")}<div class="actions">${link("All saved journeys", "history")}${link("Language preferences", "profile")}</div></div>${favourites(favs)}</div>`;
}
export async function profile() {
  const p = await api("profile"),
    name = display(p),
    u = auth.user;
  view.innerHTML =
    heading(
      "Your profile",
      "Manage your travel preferences and sign-in details.",
    ) +
    `<div class="member-grid"><section class="panel"><div class="row">${avatar(name)}<h2>${esc(u?.username || name)}</h2></div>
 <form id="prefs"><label>Display name<input name="display" required maxlength="70" autocomplete="name" value="${esc(name)}"></label>
 <label>Preferred language<select name="language">${$("#language").innerHTML}</select></label><button class="btn">Save preferences</button><small role="status"></small></form></section>
 <section class="panel"><h2>Account settings</h2>${u ? `<p>${u.email ? esc(u.email) + " · " + (u.verified ? "Verified" : "Awaiting verification") : "No verified email. Keep using your username to sign in."}</p><p>Only verified email addresses can receive recovery codes.</p><div class="actions">${link(u.verified ? "Change email" : "Add or verify email", "add-email")}${link("Change password", "change-password")}${btn("Sign Out", "logout")}</div>` : "<p>Local browser session. Sign-in settings are available on the hosted website.</p>"}</section></div>`;
  const form = $("#prefs"),
    f = form.elements;
  f.language.value = p.language || state.lang;
  form.onsubmit = async (e) => {
    e.preventDefault();
    const status = form.querySelector("small");
    form.querySelector("button").disabled = true;
    try {
      const updated = await api(
        "profile",
        { name: f.display.value, language: f.language.value },
        "PATCH",
      );
      state.lang = localStorage.lang = updated.language;
      $("#language").value = state.lang;
      toast("Preferences saved");
      go("profile", true);
    } catch (err) {
      status.textContent = err.message;
    } finally {
      form.querySelector("button").disabled = false;
    }
  };
}
actions.saveFavourite = async () => {
  if (guest()) {
    auth.target = "favourites";
    go("favourites");
    return;
  }
  await api("favourites", { journey: state.journey.id });
  toast("Saved to Favourites");
};
