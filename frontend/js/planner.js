import { guest } from "./auth.js";
import { go } from "./core.js";
import {
  $,
  view,
  heading,
  api,
  esc,
  icon,
  state,
  demo,
  t,
  local,
  setJourney,
  actions,
} from "./core.js";
import { autocomplete } from "./locations.js";

function place(name, label, value) {
  const attrs = demo()
    ? 'list="examples"'
    : `role="combobox" aria-expanded="false" aria-controls="${name}Choices" aria-autocomplete="list" aria-describedby="${name}Hint"`;
  return `<div class="place"><label for="${name}">${t(label)}</label>
 <div class="placebox">${icon(name === "source" ? "circle-dot" : "map-pin")}
 <input id="${name}" name="${name}" value="${esc(value)}" placeholder="${t(name === "source" ? "Start typing a city or address" : "Where are you going?")}" ${attrs} required minlength="2" maxlength="160" autocomplete="off">
 <ul role="listbox" aria-label="${t(label)}" id="${name}Choices" hidden></ul></div>
 <small role="status" id="${name}Hint"></small></div>`;
}
export async function planner() {
  const simulated = demo(),
    examples = simulated ? await api("demo/scenarios") : [];
  const trip = state.trip || {};
  state.trip = null;
  const recent = simulated || guest() ? [] : await api("journeys");
  const initial = simulated
    ? local(Date.now() / 1000 + 86400).slice(0, 10) + "T05:00"
    : local(Math.ceil((Date.now() / 1000 + 900) / 1800) * 1800);
  const field = (label, name, type, value = "", attr = "") =>
    `<label>${t(label)}<input type="${type}" name="${name}" value="${esc(value)}" ${attr}></label>`;
  view.innerHTML =
    heading(
      simulated ? "Interactive demo" : "Plan your journey",
      simulated
        ? "Explore a simulated drive between Hyderabad and Vijayawada. All times are in IST."
        : t(
            "Check the forecast along your drive anywhere in India. Times are in IST.",
          ),
    ) +
    `
 ${guest() && !simulated ? '<p class="guest-tip">Guest planning · Five live analyses per day. Keep this tab open to view your results. <a href="/login">Sign in to save journeys</a></p>' : ""}
 <div class="planner panel"><div class="scenic"></div><form id="plan">
 ${simulated ? `<label>Demo scenario<select name="scenario">${examples.map((s, i) => `<option value="${i}" ${i === trip.scenario ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label><datalist id="examples"><option>Hyderabad</option><option>Vijayawada</option></datalist>` : ""}
 ${!simulated && !state.config.live ? '<div class="unavailable">Live routing is unavailable. Retry after service is restored or ' + '<a href="#demo">Explore demo</a>' + "</div>" : ""}
 <div class="fields places">
 ${place("source", "Starting location", trip.source || (simulated ? "Hyderabad" : ""))}
 ${place("destination", "Destination", trip.destination || (simulated ? "Vijayawada" : ""))}
 <button type="button" class="swap" data-act="swap" aria-label="Swap locations">${icon("arrow-left-right")}</button></div>
 <div class="fields">${field("Departure date", "date", "date", initial.slice(0, 10), "required")}${field("Departure time", "time", "time", initial.slice(11), "required")}
 <label>${t("Transport")}<select name="vehicle"><option>Car</option></select></label>
 <label>${t("Maximum delay")}<select name="delay">${Array.from({ length: 7 }, (_, n) => `<option value="${n}" ${n === (trip.delay ?? 4) ? "selected" : ""}>${n} h</option>`).join("")}</select></label>
 ${field("Arrival deadline (optional)", "deadline", "datetime-local")}
 <label>${t("Language")}<select name="language">${$("#language").innerHTML}</select></label></div>
 ${!simulated && state.config.configured ? `<label class="row explain"><input type="checkbox" id="explain" checked>${t("Include a Gemini explanation using forecast values and times without place names.")}</label>` : ""}
 <p role="alert" class="error"></p><div id="progress" aria-live="polite"></div><button class="btn">${t("Analyse My Journey")} ${icon("arrow-right")}</button>
 ${simulated ? "" : '<div class="real-note">Forecasts are estimates. Visibility can change between samples. <a href="#demo">Explore the demo</a></div>'}
 </form></div>`;
  const form = $("#plan"),
    f = form.elements;
  f.language.value = state.lang;
  actions.swap = () => {
    const tmp = f.source.value;
    f.source.value = f.destination.value;
    f.destination.value = tmp;
    $("#sourceHint").textContent = $("#destinationHint").textContent = "";
  };
  if (!simulated) {
    const places = [
      ...new Set(recent.flatMap((j) => [j.plan.source, j.plan.destination])),
    ].slice(0, 6);
    for (const input of [f.source, f.destination]) autocomplete(input, places);
  }
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    const button =
      form.querySelector("button[type=submit]") ||
      form.querySelector("button:not([type])");
    const progress = $("#progress");
    const explain = !!$("#explain")?.checked;
    button.disabled = true;
    button.textContent = t("Analysing…");
    $(".error").textContent = "";
    const show = (msg) => {
      progress.textContent = msg;
      progress.classList.add("busy");
    };
    show(t("Checking locations, road conditions and arrival forecasts…"));
    const timer = setTimeout(
      () => show(t("Waiting for route and forecast providers…")),
      4200,
    );
    try {
      data.departure = data.date + "T" + data.time + ":00+05:30";
      delete data.date;
      delete data.time;
      data.deadline = data.deadline ? data.deadline + ":00+05:30" : null;
      if (
        data.source.trim().toLowerCase() ===
        data.destination.trim().toLowerCase()
      )
        throw Error(t("Choose two different locations."));
      if (
        Date.parse(data.departure) < Date.now() - 60000 ||
        Date.parse(data.departure) >= Date.now() + 6 * 86400000
      )
        throw Error(t("Choose a future departure within six days."));
      const j = await api("journeys/analyse", data);
      if (!form.isConnected) return;
      setJourney(j);
      state.lang = localStorage.lang = data.language;
      state.explanation = explain
        ? {
            id: j.id,
            route: j.route,
            stamp: j.routes[j.route].retrieved,
            pending: true,
          }
        : null;
      go("dashboard");
    } catch (e) {
      form.querySelector(".error").textContent = e.message;
    } finally {
      clearTimeout(timer);
      progress.textContent = "";
      progress.classList.remove("busy");
      button.disabled = false;
      button.textContent = t("Retry analysis");
    }
  };
}
