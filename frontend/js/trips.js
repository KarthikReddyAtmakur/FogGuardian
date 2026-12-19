import { go } from "./core.js";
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
  routeName,
  toast,
  fmt,
  vis,
  path,
  risk,
  setJourney,
  local,
  t,
  icons,
} from "./core.js";

const names = {
  start: "Enable monitoring",
  pause: "Pause",
  resume: "Resume",
  cancel: "Cancel monitoring",
  refresh: "Refresh analysis",
};
const empty = (title, copy) =>
  `<div class="panel"><h3>${title}</h3><p>${copy}</p>${link("Plan journey", "planner", "")}</div>`;
const eventCard = (e) =>
  `<article class="panel"><small>${fmt(e.time, true)} IST · ${esc(e.publish)} · #${esc(e.journey.slice(-6))}</small><h3>${e.read ? "" : "● "}${esc(t(e.type))}</h3><p>${esc(e.message)}</p><div class="actions">${btn("View journey", "open", "outline").replace("<button", '<button data-id="' + e.journey + '"')}${e.read ? "" : `<button class="quiet" data-act="read" data-id="${e.id}">${t("Mark read")}</button>`}</div></article>`;
export async function inbox() {
  const events = await api("notifications");
  $(".bell").classList.toggle(
    "unread",
    events.some((e) => !e.read),
  );
  view.innerHTML =
    heading(
      "Notifications",
      "Published means SNS accepted a request. Email receipt is unverified.",
    ) +
    `<select id="filter" aria-label="Filter notifications"><option value="">All updates</option>${[...new Set(events.map((e) => e.type))].map((s) => `<option>${esc(s)}</option>`).join("")}</select><div class="list"></div>`;
  const show = () => {
    $(".list").innerHTML =
      events
        .filter((e) => !$("#filter").value || e.type === $("#filter").value)
        .map(eventCard)
        .join("") ||
      empty("Inbox clear", "Enable monitoring to receive forecast changes.");
  };
  show();
  $("#filter").onchange = show;
}
actions.read = async (id) => {
  await api("notifications/" + id, {}, "PATCH");
  if (state.page === "monitoring") await monitoring();
  else await inbox();
};
actions.open = async (id) => {
  setJourney(await api("journeys/" + id));
  go("dashboard");
};
export async function history() {
  const records = await api("journeys");
  view.innerHTML =
    heading(
      "Journey history",
      "Saved privately for up to 30 days. Use Print / PDF in any journey to save a report.",
    ) +
    `<div class="row"><label>Search<input type="search" id="search"></label><label>Filter<select id="filter"><option value="">All journeys</option><option>Active</option><option>High</option><option>Critical</option><option>Arrived</option></select></label></div><div class="list"></div>`;
  function render() {
    const shown = records.filter(
      (j) =>
        routeName(j).toLowerCase().includes($("#search").value.toLowerCase()) &&
        (!$("#filter").value ||
          [j.status, j.monitor.state, j.risk].includes($("#filter").value)),
    );
    $(".list").innerHTML =
      shown
        .map(
          (
            j,
          ) => `<article class="panel"><small>${fmt(new Date(j.plan.departure) / 1000, true)} IST · ${j.status} · Monitoring ${j.monitor.state}</small><h3>${esc(routeName(j))}</h3>${risk(j.risk)} · ${vis(j.minimum)} · Suggested ${fmt(j.recommended, true)}
 <div class="actions">${[
   ["View journey", "open"],
   ["Repeat", "repeat"],
   ["Delete", "delete"],
 ]
   .map(
     ([label, key]) =>
       `<button class="btn small outline" data-act="${key}" data-id="${j.id}">${t(label)}</button>`,
   )
   .join("")}</div></article>`,
        )
        .join("") ||
      empty("No matching journeys", "Plan a drive to see your history here.");
  }
  render();
  $("#search").oninput = $("#filter").onchange = render;
  actions.repeat = (id) => {
    state.trip = records.find((j) => j.id === id).plan;
    go("planner");
  };
  actions.delete = async (id) => {
    if (confirm("Delete this journey, check-in and alerts?")) {
      await api("journeys/" + id, null, "DELETE");
      if (state.journey?.id === id) setJourney(null);
      await history();
    }
  };
}
export async function monitoring() {
  const all = await api("journeys"),
    j = await api(path());
  setJourney(j);
  const m = j.monitor,
    w = j.routes[j.route].windows[0],
    active = m.state === "Active",
    paused = m.state === "Paused",
    { cloud, scheduler, interval } = state.config;
  const cadence = !scheduler
    ? "schedule disabled"
    : j.demo && !cloud
      ? "60 seconds"
      : interval + " minutes";
  const controls = [];
  if (scheduler) controls.push(active ? "pause" : paused ? "resume" : "start");
  if (active || paused) controls.push("cancel");
  controls.push("refresh");
  view.innerHTML =
    heading("Monitoring", routeName(j)) +
    `<div class="panel"><h3>${active ? '<span class="pulse"></span>' : ""}${m.state} · ${cloud ? "AWS Scheduler" : "Local worker"} · ${cadence}</h3>
 <p>Current ${risk(w.risk)} ${vis(w.minimum)} · Previous ${m.previous ? risk(m.previous.risk) + " " + vis(m.previous.minimum) : "—"}</p>
 <p>Last check ${fmt(m.last, true)}${scheduler ? " · " + (cloud ? "Eligible from " : "Next check ") + fmt(m.next, true) : ""} · Ends ${fmt(w.arrival, true)} IST</p>
 ${m.error ? `<p class="error">${esc(m.error)}</p>` : ""}
 ${scheduler ? "" : "<p>Automatic checks are off. Use Refresh analysis for a one-time update.</p>"}
 ${scheduler && !active && !paused ? `<label class="row"><input type="checkbox" id="consent">I agree to periodic checks and in-app updates for this trip.</label>${state.config.email ? '<label class="row"><input type="checkbox" id="email">Also publish to my approved SNS email topic</label>' : ""}` : ""}
 <div class="actions">${controls.map((name, i) => btn(names[name], name, i ? "outline" : "")).join("")}${link("View journey", "dashboard")}</div></div>
 ${demo() ? `<div class="panel"><h3>${icon("cloud-sun")} Simulate a forecast</h3><p>${scheduler ? "Enable monitoring first to create simulated alerts." : "Manual changes use simulated data. Automatic alerts are off."}</p><div class="actions">${btn("Improve visibility", "improve")}${btn("Worsen visibility", "worsen")}${btn("Run check", "check")}</div></div>` : ""}
 <div class="panel"><h3>Active journeys</h3>${
   all
     .filter((a) => a.monitor.state === "Active")
     .map(
       (a) =>
         `<button class="quiet" data-id="${a.id}" data-act="watch">${esc(routeName(a))} · ${fmt(a.arrival, true)}</button>`,
     )
     .join("") || "<p>No active journeys.</p>"
 }
 <details><summary>Check history</summary>${m.history.map((h) => `<p>${fmt(h.time, true)} · ${vis(h.minimum)} · ${risk(h.risk)}</p>`).join("") || "No checks yet."}</details></div>
 <div class="list"><h3>Journey alerts</h3>${j.events.slice(0, 5).map(eventCard).join("")}</div>`;
  actions.watch = async (id) => {
    setJourney(await api("journeys/" + id));
    await monitoring();
  };
  for (const action of Object.keys(names))
    actions[action] = async () => {
      const updated = await api(path() + "/monitor", {
        action,
        consent: !!$("#consent")?.checked,
        email: !!$("#email")?.checked,
      });
      setJourney(updated);
      await monitoring();
      toast("Monitoring · " + updated.monitor.state);
    };
  for (const change of ["improve", "worsen", "check"])
    actions[change] = async () => {
      const updated = await api("demo/simulate-weather-change", {
        id: j.id,
        change,
      });
      setJourney(updated);
      await monitoring();
      toast(
        updated.events[0]?.id !== j.events[0]?.id
          ? "New simulated alert"
          : "Forecast checked",
      );
    };
  icons();
}
export async function family() {
  view.innerHTML = heading(
    "Family check-ins",
    "Use only when safely stopped. A missed check-in cannot prove an accident.",
  );
  if (!demo()) {
    view.innerHTML += empty(
      "Simulation only",
      "No live family contact is configured. Try Demo Mode in Settings.",
    );
    return;
  }
  const contacts = await api("contacts"),
    j = state.journey,
    f = j.family;
  view.insertAdjacentHTML(
    "beforeend",
    `<section class="panel"><h3>${esc(routeName(j))}</h3><p>Simulation only. Use a fictional alias. No emails, GPS tracking or emergency calls. Reminders at +15 and +30 min. A simulated contact alert follows at +45 min.</p>
 <form id="contact"><label>Family alias<input name="name" maxlength="50" required></label><label class="row"><input type="checkbox" name="consent" required>Contact agreed to this simulation</label><div><button class="btn small">Add contact</button></div></form></section>
 ${
   contacts.length
     ? `<section class="panel"><h3>${f ? (f.departed ? "In transit" : "Check-in enabled") : "Plan check-in"}</h3>
 <label>Approved contact<select id="who">${contacts.map((c) => `<option value="${c.id}" ${f?.contact === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label>${btn("Remove contact", "remove", "quiet")}
 <label>Expected arrival · IST<input type="datetime-local" id="eta" value="${local(f?.eta || j.routes[j.route].windows[0].arrival)}"></label>
 <label class="row"><input id="allow" type="checkbox">I approve these reminders and simulated contact alert.</label>
 <div class="actions">${btn(f ? "Update arrival" : "Enable check-in", "enable", "")}${f ? btn("Confirm departure", "depart") + btn("Confirm arrival", "arrive") + btn("Disable check-in", "disable") + btn("Cancel journey", "cancelTrip") + btn("Simulate missed arrival", "missed") : ""}</div></section>`
     : ""
 }`,
  );
  $("#contact").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("contacts", {
        name: e.target.elements.name.value,
        consent: e.target.elements.consent.checked,
      });
      await family();
    } catch (err) {
      toast(err.message);
    }
  };
  actions.remove = async () => {
    await api("contacts/" + $("#who").value, null, "DELETE");
    await family();
  };
  for (const cmd of ["enable", "depart", "arrive", "disable", "cancelTrip"])
    actions[cmd] = async () => {
      const action = cmd === "cancelTrip" ? "cancel" : cmd;
      setJourney(
        await api(path() + "/check-in", {
          action,
          contact: $("#who").value,
          eta: $("#eta").value + ":00+05:30",
          consent: $("#allow").checked,
        }),
      );
      toast(state.journey.status);
      await family();
    };
  actions.missed = async () => {
    setJourney(
      await api("demo/simulate-weather-change", { id: j.id, change: "missed" }),
    );
    go("notifications");
  };
}
