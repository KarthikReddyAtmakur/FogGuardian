import { api, t } from "./core.js";

// Focus stays in the text field while the highlighted option changes.
export function autocomplete(input, recent) {
  const list = document.getElementById(input.getAttribute("aria-controls"));
  const hint = document.getElementById(input.name + "Hint");
  let timer,
    index = -1,
    version = 0;
  function close() {
    clearTimeout(timer);
    version++;
    index = -1;
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function choose(button) {
    input.value = button.textContent;
    close();
    hint.textContent = "";
    input.focus();
  }
  function show(labels) {
    index = -1;
    list.replaceChildren();
    labels.forEach((label, n) => {
      const option = document.createElement("li");
      option.setAttribute("role", "option");
      option.id = input.name + "Option" + n;
      option.textContent = label;
      option.onpointerdown = (e) => e.preventDefault();
      option.onclick = () => choose(option);
      list.append(option);
    });
    list.hidden = !labels.length;
    input.setAttribute("aria-expanded", String(labels.length > 0));
  }
  function lookup() {
    close();
    const id = version,
      q = input.value.trim();
    if (q.length < 3) {
      hint.textContent = q ? t("Type at least three characters") : "";
      return;
    }
    hint.textContent = t("Searching India…");
    timer = setTimeout(async () => {
      try {
        const choices = await api(
          "locations/search?q=" + encodeURIComponent(q),
        );
        if (id !== version || !input.isConnected) return;
        show(choices);
        hint.textContent = choices.length
          ? t("Choose a match") + " · " + choices.length
          : t("No matches. Add a district or state.");
      } catch (e) {
        if (id === version) hint.textContent = e.message;
      }
    }, 420);
  }
  input.oninput = lookup;
  input.onfocus = () => {
    if (!input.value && recent.length) {
      hint.textContent = t("Recent places");
      show(recent);
    }
  };
  input.onblur = () => {
    close();
    if (list.childElementCount) hint.textContent = "";
  };
  input.onkeydown = (e) => {
    if (e.key === "Escape") {
      close();
      hint.textContent = "";
      return;
    }
    if (list.hidden) {
      if (e.key === "ArrowDown") lookup();
      return;
    }
    if (e.key === "Enter" && index >= 0) {
      e.preventDefault();
      choose(list.children[index]);
      return;
    }
    if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
    e.preventDefault();
    const n = list.children.length;
    index =
      e.key === "ArrowDown" ? (index + 1) % n : index <= 0 ? n - 1 : index - 1;
    Array.from(list.children).forEach((el, i) =>
      el.setAttribute("aria-selected", String(i === index)),
    );
    const active = list.children[index];
    input.setAttribute("aria-activedescendant", active.id);
    active.scrollIntoView({ block: "nearest" });
  };
}
