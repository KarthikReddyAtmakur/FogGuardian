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
} from "./core.js";
export function assistant() {
  const j = state.journey,
    r = j.routes[j.route],
    w = r.windows[0];
  view.innerHTML =
    heading("Travel assistant", routeName(j)) +
    `<section class="panel"><div class="row"><span class="tile violet">${icon("sparkles")}</span><strong>${demo() ? "Rule-based demo" : esc(state.config.ai) + " · structured tools"}</strong></div><p>Forecast · ${fmt(r.retrieved, true)} IST · ${vis(w.minimum)} minimum. Verify generated text against the dashboard.</p>
 <div class="actions">${["Why this rating?", "Compare routes", "Delay by one hour?", "Monitor my journey"].map((s, i) => btn(s, "suggest" + i, "quiet")).join("")}</div>
 <div id="messages" aria-live="polite">${state.messages.map((m) => `<div class="message ${m.mine ? "mine" : ""}">${esc(m.text)}</div>`).join("")}</div>
 <form id="chat"><label>Your question<input name="question" required maxlength="500" autocomplete="off"></label>
 ${demo() ? "" : '<label class="row"><input type="checkbox" name="consent">Share this question, recent turns and route estimates with the configured model. Omit private details.</label>'}
 <div class="actions"><button class="btn small">Ask ${icon("send")}</button>${demo() ? "" : btn("Use rules", "rules")}${btn("Reset", "reset")}</div></form>
 <div class="actions" id="voice"></div></section>`;
  const form = $("#chat"),
    input = form.elements.question;
  for (let i = 0; i < 4; i++)
    actions["suggest" + i] = () => {
      input.value = $("[data-act=suggest" + i + "]").textContent;
      input.focus();
    };
  actions.reset = () => {
    state.messages = [];
    window.speechSynthesis?.cancel();
    assistant();
    window.lucide.createIcons();
  };
  function message(text, mine = false) {
    const el = document.createElement("div");
    el.className = "message" + (mine ? " mine" : "");
    el.textContent = text;
    $("#messages").append(el);
    state.messages.push({ mine, text });
    return el;
  }
  async function ask(fallback) {
    if (form.ariaBusy === "true") return;
    const question = input.value.trim() || "Explain this recommendation";
    const consent = !!form.elements.consent?.checked;
    if (!demo() && !fallback && !consent)
      return toast("Confirm sharing or choose Use rules.");
    const history = state.messages.slice(-4).map((m) => m.text.slice(0, 400));
    message(question, true);
    input.value = "";
    form.ariaBusy = "true";
    const submit = form.querySelector("button");
    submit.disabled = true;
    submit.textContent = demo()
      ? "Reading forecast…"
      : "Checking journey tools…";
    try {
      const response = await api("assistant/chat", {
        id: j.id,
        question,
        language: state.lang,
        history,
        fallback,
        consent,
      });
      if (!form.isConnected) return;
      message(
        response.provider +
          "\n" +
          response.answer +
          (response.tools.length
            ? "\nTools · " + response.tools.join(", ")
            : ""),
      );
      if (response.proposal)
        $("#voice").innerHTML = link(
          "Review " +
            (response.proposal === "cancel_monitoring"
              ? "cancellation"
              : "monitoring"),
          "monitoring",
        );
      else $("#voice").replaceChildren();
      if (window.speechSynthesis) {
        $("#voice").insertAdjacentHTML(
          "beforeend",
          btn("Listen", "listen") +
            btn("Pause / resume", "pauseVoice") +
            btn("Stop", "stopVoice"),
        );
        actions.listen = () => {
          const synth = window.speechSynthesis;
          const voice = synth
            .getVoices()
            .find((v) => v.lang.startsWith(state.lang));
          if (!voice) return toast("No matching voice on this device.");
          const u = new SpeechSynthesisUtterance(response.answer);
          u.voice = voice;
          u.lang = voice.lang;
          synth.cancel();
          synth.speak(u);
        };
        actions.pauseVoice = () =>
          window.speechSynthesis.paused
            ? window.speechSynthesis.resume()
            : window.speechSynthesis.pause();
        actions.stopVoice = () => window.speechSynthesis.cancel();
      }
    } catch (e) {
      toast(e.message);
    } finally {
      form.ariaBusy = "false";
      submit.disabled = false;
      submit.textContent = "Ask";
    }
  }
  actions.rules = () => ask(true);
  form.onsubmit = (e) => {
    e.preventDefault();
    ask(false);
  };
}
