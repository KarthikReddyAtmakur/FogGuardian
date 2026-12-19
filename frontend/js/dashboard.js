import { guest } from "./auth.js";
import {
  $,
  view,
  esc,
  icon,
  state,
  demo,
  t,
  fmt,
  vis,
  risk,
  routeName,
  btn,
  link,
  api,
  setJourney,
  path,
  actions,
  icons,
} from "./core.js";
const colors = {
  Critical: "#941234",
  High: "#e43d46",
  Elevated: "#eb7d1c",
  Moderate: "#deb21a",
  "Lower fog-related risk": "#14945c",
  Unknown: "#748294",
};
let map,
  chart,
  selected = 0,
  journeyId;
const value = (v, unit) => (v == null ? "—" : v + unit);
const condition = (code) =>
  ({
    0: "Clear",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime fog",
  })[code] ?? value(code, " WMO");
const duration = (s) =>
  Math.floor(s / 3600) + " h " + Math.round((s % 3600) / 60) + " min";
const stats = (entries) =>
  entries
    .map(
      ([label, v]) =>
        `<div><small>${t(label)}</small><strong>${v}</strong></div>`,
    )
    .join("");
function popup(p, r) {
  return `<strong>${esc(p.label)}</strong><br>${risk(r.risk)} · ${vis(r.visibility)}<br>ETA ${fmt(r.eta, true)} IST<br>${value(r.temperature_2m, " °C")} · ${value(r.relative_humidity_2m, "% RH")} · ${condition(r.weather_code)}<br>Forecast ${fmt(r.forecast, true)}`;
}
function drawMap(j, r, w) {
  const L = window.L;
  map = L.map("map", {
    scrollWheelZoom: false,
    zoomControl: false,
    attributionControl: true,
    zoomSnap: 0.25,
  });
  L.control.zoom({ position: "bottomleft" }).addTo(map);
  const latlon = ([x, y]) => [y, x];
  if (!j.demo || $("#tiles")?.checked)
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution:
        '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
    }).addTo(map);
  else {
    map.attributionControl.addAttribution("Simulated geometry · schematic");
    L.imageOverlay(
      "assets/terrain.svg",
      [
        [15.4, 76.75],
        [18.5, 82.4],
      ],
      { interactive: false },
    ).addTo(map);
  }
  const lines = j.routes.map((route) => route.geometry.map(latlon));
  map.fitBounds(L.latLngBounds(lines.flat()), {
    padding: [48, 55],
    maxZoom: 14,
  });
  lines.forEach((line, i) =>
    L.polyline(
      line,
      i === j.route
        ? { color: "white", weight: 11 }
        : { color: "#728fae", weight: 4, dashArray: "6 8" },
    ).addTo(map),
  );
  const points = r.points;
  points.forEach((p, i) => {
    const a = w.readings[i],
      next = points[i + 1];
    if (next) {
      const line = [
        latlon(p.xy),
        ...lines[j.route].slice(p.index, next.index),
        latlon(next.xy),
      ];
      const layer = L.polyline(line, {
        color: colors[a.segment],
        weight: 7,
        className: "segment",
      }).addTo(map);
      layer.bindPopup(
        `Section · ${risk(a.segment)}<hr>${popup(p, a)}<hr>${popup(next, w.readings[i + 1])}`,
      );
    }
  });
  points.forEach((p, i) => {
    const a = w.readings[i],
      end = !i || i === points.length - 1;
    const marker = L.marker(latlon(p.xy), {
      title: p.label,
      alt: p.label,
      icon: L.divIcon({
        className: end ? "pin" : "point",
        html: end ? (i ? "B" : "A") : "",
        iconSize: end ? [28, 28] : [12, 12],
      }),
      zIndexOffset: end ? 900 : 0,
    })
      .addTo(map)
      .bindPopup(popup(p, a));
    if (end || w.worst === i)
      marker.bindTooltip(
        end
          ? j.demo
            ? esc(p.label)
            : i
              ? "Arrival"
              : "Start"
          : vis(a.visibility),
        {
          permanent: true,
          direction: end ? "top" : "bottom",
          offset: [0, end ? -16 : 9],
        },
      );
  });
}
const metrics = {
  "Visibility by distance": ["visibility", "m"],
  "Visibility by arrival": ["visibility", "m"],
  "Departure comparison": ["minimum", "m"],
  "Fog exposure": ["exposure", "%"],
  Temperature: ["temperature_2m", "°C"],
  Humidity: ["relative_humidity_2m", "%"],
  Wind: ["wind_speed_10m", "km/h"],
  Precipitation: ["precipitation", "mm"],
};
function drawChart(r, w) {
  chart?.destroy();
  const name = $("#metric").value,
    [key, unit] = metrics[name],
    compare = ["exposure", "minimum"].includes(key);
  const items = compare ? r.windows : w.readings;
  const data = items.map((item, i) => ({
    x: compare
      ? item.departure
      : name.endsWith("distance")
        ? r.points[i].km
        : item.eta,
    y: item[key],
  }));
  const distance = name.endsWith("distance");
  const label = (x) => (distance ? Number(x.toFixed(1)) + " km" : fmt(x));
  const vals = data.map((d) => d.y).filter(Number.isFinite);
  $("#chartText").textContent =
    name +
    " · " +
    (vals.length
      ? Math.min(...vals) + "–" + Math.max(...vals) + " " + unit
      : "Unavailable") +
    " · " +
    vals.length +
    "/" +
    data.length +
    " samples";
  chart = new window.Chart($("#chart"), {
    type: compare ? "bar" : "line",
    data: {
      datasets: [
        {
          data,
          label: name + " (" + unit + ")",
          borderColor: "#177aea",
          pointBackgroundColor: items.map((a) => colors[a.risk]),
          pointRadius: 4,
          backgroundColor: compare
            ? items.map((a) => colors[a.risk])
            : "#1996ff16",
          fill: true,
          borderRadius: 5,
          spanGaps: false,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: document.body.classList.contains("still")
        ? false
        : { duration: 450 },
      scales: {
        x: {
          type: "linear",
          ticks: { maxTicksLimit: 6, callback: label },
          grid: { display: false },
        },
        y: { title: { display: true, text: unit }, beginAtZero: compare },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { title: (items) => label(items[0].parsed.x) } },
      },
      onClick: (e, points) => {
        if (compare && points.length) choose(points[0].index);
      },
    },
  });
}
function choose(index) {
  selected = index;
  dashboard();
  icons();
}
export function clearDashboard() {
  map?.remove();
  map = null;
  chart?.destroy();
  chart = null;
}
// One request per new live plan, independent of forecast rendering and chart previews.
async function explain(j, r) {
  const panel = $("#explanation");
  if (!panel) return;
  const item = state.explanation;
  if (
    !item ||
    item.id !== j.id ||
    item.route !== j.route ||
    item.stamp !== r.retrieved
  ) {
    panel.textContent =
      t("Rule-based recommendation") + " · " + $(".advice p").textContent;
    return;
  }
  if (item.pending) {
    item.pending = false;
    item.promise = api("assistant/chat", {
      id: j.id,
      language: state.lang,
      question: "Compare departures",
      summary: true,
      consent: true,
    }).catch(() => ({
      provider: "Gemini unavailable · Rule-based explanation",
      answer: $(".advice p")?.textContent || "Review the dashboard.",
      tools: [],
    }));
  }
  panel.textContent = t("Preparing your explanation…");
  const result = await item.promise;
  if (!panel.isConnected) return;
  panel.textContent =
    result.provider +
    " · " +
    result.answer +
    (result.tools.length ? " · " + result.tools.join(", ") : "");
}
export function dashboard() {
  clearDashboard();
  const j = state.journey,
    r = j.routes[j.route];
  if (j.id !== journeyId) {
    selected = 0;
    journeyId = j.id;
  }
  if (!j.demo)
    $("#mode").textContent =
      Date.now() / 1000 - r.retrieved > 7200
        ? "Expired forecast"
        : r.windows[0].missing
          ? "Partial forecast · Open-Meteo"
          : "Live forecast · Open-Meteo";
  const w = r.windows[selected],
    base = r.windows[0],
    best = r.windows[r.best],
    worst = r.points[w.worst],
    temps = w.readings.map((a) => a.temperature_2m).filter(Number.isFinite);
  const stale = !demo() && Date.now() / 1000 - r.retrieved > 7200;
  const recommendation = stale
    ? "Refresh expired forecast"
    : !best
      ? "No eligible window"
      : r.best === 0
        ? "No better window"
        : fmt(best.departure);
  const reason = stale
    ? "This saved forecast is over two hours old. Treat conditions as unknown."
    : !best
      ? "Coverage or the arrival deadline rules out every window. Review conditions before travelling."
      : r.best === 0
        ? "No later option reduces severity or exposure within your constraints."
        : `Minimum visibility ${vis(base.minimum)} → ${vis(best.minimum)}. Arrive at ${fmt(best.arrival, true)}, ${(best.departure - base.departure) / 60} min later.`;
  view.innerHTML = `<div class="row spread heading"><div><small>${fmt(w.departure, true)} IST · ${selected ? "Window preview" : "Planned departure"}</small><h1>${esc(routeName(j))}</h1></div><div class="actions">${j.demo ? "" : btn("Save favourite", "saveFavourite", "outline", "heart")}${btn("Print / PDF", "print", "outline", "download")}</div></div>
 ${j.demo ? "" : `<p class="guest-tip">${guest() ? 'Temporary result · <a href="/register">Create an account to save future trips</a>' : 'Saved to <a href="/history">My Journeys</a>'}</p>`}
 ${!stale && r.current?.forecast ? `<p class="weather-now">${icon("cloud-sun")} Current estimate at origin · ${fmt(r.current.forecast, true)} IST · ${r.current.temperature_2m ?? "—"} °C · ${vis(r.current.visibility)} visibility · Model estimate, not a roadside observation</p>` : ""}
 ${j.demo && j.plan.scenario === 6 ? '<div class="panel">Family reminder simulation · ' + link("Family check-ins", "family") + "</div>" : ""}
 <div class="panel metrics">${stats([
   ["Fog risk", risk(stale ? "Unknown" : w.risk)],
   ["Minimum visibility", stale ? "—" : vis(w.minimum)],
   ["Distance", r.km.toFixed(1) + " km"],
   ["Duration", duration(r.seconds)],
   ["Arrival", fmt(w.arrival)],
 ])}</div>
 <div class="dash"><section class="panel mapbox"><div class="row spread"><h3>${t("Route conditions")}</h3>${demo() ? '<label class="row tilecheck"><input id="tiles" type="checkbox"> Online map</label>' : ""}</div>
 <div id="map" role="region" aria-label="Journey map"></div><div class="legend">${Object.entries(
   colors,
 )
   .map(([name, c]) => `<span><b style="background:${c}"></b>${t(name)}</span>`)
   .join("")}</div>
 <small>${r.simplified ? "Simplified road geometry · " : ""}${demo() ? "Illustrative alignment · Simulated readings" : "© openrouteservice.org by HeiGIT | Map data © OpenStreetMap contributors"}</small></section>
 <div class="stack"><section class="panel advice"><span class="cap">${icon("sunrise")} ${t("Suggested departure")}</span><h2>${recommendation}</h2><p>${reason}</p><div class="actions">${link("Ask assistant", "assistant", "")}${link(j.monitor.state === "Active" ? "Monitoring active" : "Monitor", "monitoring")}</div></section>
 <section class="panel"><h3>${t("Fog exposure")} · ${w.exposure}%</h3><div class="meter"><div style="width:${w.exposure}%"></div></div><p>${w.affected} km across ${w.sections} high or critical sections. ${w.unknown} km unknown.</p><small>Estimated distance share, not accident probability.</small></section></div></div>
 ${!j.demo && !selected && !stale ? '<section class="panel"><h3>' + icon("sparkles") + " " + t("Journey guidance") + '</h3><p id="explanation" role="status"></p><small>' + t("Atmospheric forecast only. Actual road visibility may differ.") + "</small></section>" : ""}
 <section class="panel"><h3>${t("Why this rating?")}</h3><p>${worst ? "Lowest known visibility near " + esc(worst.label) + " at " + fmt(w.readings[w.worst].eta, true) + " · " + vis(w.minimum) + "." : "No visibility data."} ${w.missing ? "Incomplete forecast. Unknown sections can hide worse conditions." : ""}</p>
 <p>${w.coverage}% distance covered · ${w.missing} of ${r.points.length} points missing · ${demo() ? "Simulated forecast" : "Open-Meteo"} retrieved ${fmt(r.retrieved, true)} IST · horizon ${fmt(r.horizon, true)}</p>
 <details><summary>How the estimates work</summary><p>Critical below 50 m, high below 200 m, elevated below 500 m, moderate below 1,000 m, otherwise lower fog-related risk. We use the worse endpoint for each section. Unknown endpoints leave the distance unclassified. The headline reflects the worst known sample. Times use road steps when available or proportional distance. Forecasts are matched within 30 minutes of arrival.</p></details></section>
 <section class="panel"><h3>${t("Departure options")}</h3><p>Preview a window on the map. Monitoring follows the original departure. We require full coverage and respect your deadline, then minimise severity, exposure and delay.</p><div class="options">${r.windows.map((a, i) => `<button data-act="window" data-id="${i}" aria-pressed="${selected === i}"><small>${!a.allowed ? "Late" : i === r.best && !stale ? "Suggested" : i ? "+" + i * 30 + " min" : "Planned"}</small><strong>${fmt(a.departure)}</strong>${risk(a.risk)}<small>${vis(a.minimum)} · ${a.exposure}%</small></button>`).join("")}</div></section>
 <section class="panel"><h3>Compare roads</h3><div class="actions">${j.routes
   .map((a, i) => {
     const b = a.windows[selected];
     return `<button class="road" data-act="route" data-id="${i}" aria-pressed="${i === j.route}"><strong>${esc(a.name)} · ${a.km.toFixed(1)} km · ${duration(a.seconds)}</strong><br>${risk(b.risk)} ${vis(b.minimum)} · ${b.exposure}% exposed · ${b.sections} sections · ${b.coverage}% coverage</button>`;
   })
   .join(
     "",
   )}</div><small>${j.routes.length === 1 ? "No alternative supplied for this journey." : "A longer route can reduce exposure. Compare arrival times and coverage before switching."}</small></section>
 <section class="panel"><div class="row spread"><h3>Weather trends</h3><select id="metric" aria-label="Chart metric">${Object.keys(
   metrics,
 )
   .map((n) => "<option>" + n + "</option>")
   .join("")}</select></div>
 <div class="chart"><canvas id="chart" role="img" aria-label="Journey weather chart" aria-describedby="chartText"></canvas></div><p id="chartText"></p><small>Mean visibility ${vis(w.missing ? null : Math.round(w.readings.reduce((s, a) => s + a.visibility, 0) / r.points.length))} · Temperature ${temps.length ? Math.min(...temps) + "–" + Math.max(...temps) + " °C" : "—"}</small></section>
 <details class="panel samples"><summary>Route samples · ${r.points.length} points</summary><div class="scroll"><table><thead><tr><th>Location</th><th>km</th><th>ETA</th><th>Visibility</th><th>Risk</th><th>°C</th><th>RH %</th><th>Dew °C</th><th>Rain mm</th><th>Wind / gust km/h</th><th>Weather</th><th>Forecast</th></tr></thead><tbody>${r.points
   .map((p, i) => {
     const a = w.readings[i];
     return (
       "<tr>" +
       [
         esc(p.label),
         p.km.toFixed(1),
         fmt(a.eta),
         vis(a.visibility),
         risk(a.risk),
         a.temperature_2m,
         a.relative_humidity_2m,
         a.dew_point_2m,
         a.precipitation,
         value(a.wind_speed_10m, "") + " / " + value(a.wind_gusts_10m, ""),
         condition(a.weather_code),
         fmt(a.forecast, true),
       ]
         .map((x) => "<td>" + (x ?? "—") + "</td>")
         .join("") +
       "</tr>"
     );
   })
   .join("")}</tbody></table></div></details>`;
  drawMap(j, r, w);
  drawChart(r, w);
  explain(j, r);
  if ($("#tiles"))
    $("#tiles").onchange = () => {
      map.remove();
      drawMap(j, r, w);
    };
  $("#metric").onchange = () => drawChart(r, w);
  actions.print = () => window.print();
  actions.window = (id) => choose(+id);
  actions.route = async (id) => {
    if (guest()) {
      j.route = +id;
    } else if (+id !== j.route)
      setJourney(await api(path() + "/select?route=" + id, {}));
    choose(selected);
  };
}
