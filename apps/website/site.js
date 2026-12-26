// All examples run locally. No credentials, storage or network calls.
const german = document.documentElement.lang === "de";
const localize = (de, en) => (german ? de : en);

// Bookmarks from the single-page site may still point to the old sections.
function redirectSection() {
  const route = new Map([
    ["#workflow", "demo/"],
    ["#downloads", "downloads/"],
  ]).get(location.hash);
  if (route) location.replace(localize("/", "/en/") + route + location.search);
}

const menu = document.querySelector(".menu");
const navigation = document.getElementById("navigation");
menu.hidden = false;
menu.addEventListener("click", () => {
  menu.setAttribute(
    "aria-expanded",
    menu.getAttribute("aria-expanded") !== "true",
  );
});
navigation.addEventListener("click", () =>
  menu.setAttribute("aria-expanded", false),
);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
    menu.setAttribute("aria-expanded", false);
    menu.focus();
  }
});

// Keep fragment links useful across translations, including chapter and OS choices.
function languageLinks(search) {
  const hash = document.getElementById(location.hash.slice(1))
    ? location.hash
    : "";
  for (const link of document.querySelectorAll(".switch a")) {
    link.setAttribute("href", link.pathname + (search ?? link.search) + hash);
  }
}
window.addEventListener("hashchange", () => languageLinks());
languageLinks();

function desktopDemo() {
  const desktop = document.getElementById("desktop");
  const workspace = desktop.querySelector(".workspace");
  const fields = desktop.querySelectorAll("[data-field]");
  const examples = [...document.querySelectorAll("[data-example]")];
  const actions = document.querySelector(".decision");
  // The invoice is already rendered, even if scripting is disabled.
  const invoice = examples.find(
    (button) => button.dataset.example === "invoice",
  );
  for (const field of fields) {
    invoice.dataset[field.dataset.field] = field.textContent;
  }

  function show(active) {
    for (const state of desktop.querySelectorAll(".review [id]")) {
      state.hidden = state.id !== active;
    }
    for (const button of actions.children) {
      button.hidden =
        (button.dataset.show === "pending") === (active === "pending");
    }
    const params = new URLSearchParams();
    if (workspace.dataset.kind !== "invoice")
      params.set("example", workspace.dataset.kind);
    if (active !== "pending") params.set("decision", active);
    languageLinks(params.size ? `?${params}` : "");
  }

  function select(button, active = "pending") {
    workspace.dataset.kind = button.dataset.example;
    for (const option of examples) {
      option.setAttribute("aria-pressed", option === button);
    }
    for (const field of fields) {
      field.textContent = button.dataset[field.dataset.field];
    }
    show(active);
  }

  const query = new URLSearchParams(location.search);
  const chosen = examples.find(
    (button) => button.dataset.example === query.get("example"),
  );
  const decision = query.get("decision");
  select(
    chosen || invoice,
    ["approved", "rejected"].includes(decision) ? decision : "pending",
  );
  for (const button of examples) {
    button.disabled = false;
    button.addEventListener("click", () => {
      select(button);
      desktop.scrollIntoView({ block: "nearest" });
    });
  }
  actions.hidden = false;
  actions.addEventListener("click", (event) => {
    const active = event.target.closest("[data-show]")?.dataset.show;
    if (!active) return;
    show(active);
    actions
      .querySelector("button:not([hidden])")
      .focus({ preventScroll: true });
  });
}

function editorTour() {
  const shot = document.querySelector(".shot");
  const stages = [...document.querySelectorAll(".stages section")];
  const image = shot.querySelector("img");
  const title = image.alt;
  function show(index) {
    shot.dataset.view = index;
    stages.forEach((stage, i) => {
      stage.querySelector("button").setAttribute("aria-pressed", index === i);
      stage.querySelector("p").hidden = index !== i;
    });
    image.alt = title + " · " + stages[index].querySelector("h2").textContent;
  }
  stages.forEach((stage, index) => {
    const heading = stage.querySelector("h2");
    const button = document.createElement("button");
    button.textContent = index + 1 + ". " + heading.textContent;
    heading.replaceChildren(button);
    button.addEventListener("click", () => show(index));
  });
  const expand = document.querySelector(".expand");
  expand.hidden = false;
  expand.addEventListener("click", () =>
    document.querySelector("#workflow dialog").showModal(),
  );
  show(0);
}

function copyButton(pre) {
  const block = document.createElement("div");
  block.className = "commands";
  const bar = document.createElement("div");
  const button = document.createElement("button");
  const label = localize("Kopieren", "Copy");
  button.textContent = label;
  button.setAttribute("aria-live", "polite");
  bar.append(pre.dataset.shell || "Terminal", button);
  pre.replaceWith(block);
  block.append(bar, pre);
  let timer;
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(pre.textContent);
      button.textContent = localize("Kopiert", "Copied");
    } catch {
      const selection = getSelection();
      selection.selectAllChildren(pre);
      button.textContent = localize(
        "Markiert · Strg/⌘ + C",
        "Selected · Ctrl/⌘ + C",
      );
    }
    clearTimeout(timer);
    timer = setTimeout(() => {
      button.textContent = label;
    }, 2500);
  });
}

function manual() {
  const toc = document.getElementById("chapters");
  const links = [...toc.querySelectorAll("a")];
  const tools = document.querySelector(".tools");
  const toggle = tools.querySelector("button");
  const input = tools.querySelector("input");
  const status = toc.querySelector("[role=status]");
  const chapters = [...document.querySelectorAll(".manual article")];
  const originalTitle = document.title;
  const normalize = (text) =>
    text
      .toLowerCase()
      .replace(/[\s._-]+/g, " ")
      .trim();
  const terms = new Map();
  for (const term of document.querySelectorAll(".manual dt")) {
    for (const name of term.textContent.split(" / ")) {
      terms.set(name.split(" ")[0].toLowerCase(), term);
    }
  }
  const index = chapters.map((chapter) => {
    const panes = [...chapter.querySelectorAll("[data-tab]")];
    return {
      chapter,
      panes,
      text: normalize(chapter.textContent),
      sections: panes.map((pane) => normalize(pane.textContent)),
    };
  });

  function expand(open) {
    toggle.setAttribute("aria-expanded", open);
    toc.classList.toggle("expanded", open);
  }
  function search() {
    const query = normalize(input.value);
    const term = terms.get(input.value.trim().toLowerCase());
    let count = 0;
    links.forEach((link, i) => {
      const { chapter, text, panes, sections } = index[i];
      link.hidden = term
        ? !chapter.contains(term)
        : !text.includes(query) &&
          !normalize(chapter.dataset.label).includes(query);
      if (link.hidden) return;
      count++;
      const pane = query
        ? panes[sections.findIndex((value) => value.includes(query))]
        : null;
      link.setAttribute("href", "#" + (term || pane || chapter).id);
      const label = term?.textContent || pane?.dataset.tab;
      link.textContent = chapter.dataset.label + (label ? " · " + label : "");
    });
    for (const group of toc.querySelectorAll("section")) {
      group.hidden = !group.querySelector("a:not([hidden])");
    }
    status.hidden = count > 0;
    status.textContent = count
      ? ""
      : localize(
          "Kein Treffer. Versuche „Port“ oder „Token“.",
          "No results. Try “port” or “token”.",
        );
  }
  function reset() {
    input.value = "";
    search();
    expand(false);
  }

  for (const group of document.querySelectorAll(".choices")) {
    const tabs = document.createElement("div");
    tabs.className = "tabs";
    for (const pane of group.children) {
      const tab = document.createElement("a");
      tab.href = "#" + pane.id;
      tab.textContent = pane.dataset.tab;
      tabs.append(tab);
    }
    group.prepend(tabs);
  }
  function show(scroll) {
    const target = document.getElementById(location.hash.slice(1));
    const active = target?.closest(".manual article") || chapters[0];
    const pane = target?.closest("[data-tab]");
    reset();
    index.forEach(({ chapter, panes }, i) => {
      chapter.hidden = chapter !== active;
      if (chapter !== active) {
        links[i].removeAttribute("aria-current");
        return;
      }
      links[i].setAttribute("aria-current", "page");
      const selected = pane || panes[0];
      panes.forEach((section) => {
        section.hidden = section !== selected;
      });
      for (const tab of chapter.querySelectorAll(".tabs a")) {
        if (tab.hash === "#" + selected.id)
          tab.setAttribute("aria-current", "true");
        else tab.removeAttribute("aria-current");
      }
    });
    document.title =
      active.querySelector("h1").textContent + " · " + originalTitle;
    languageLinks();
    if (scroll) {
      const destination = target?.matches("dt")
        ? target
        : active.querySelector("h1");
      destination.tabIndex = -1;
      destination.focus({ preventScroll: true });
      if (destination === target)
        destination.scrollIntoView({ block: "center" });
      else window.scrollTo(0, 0);
    }
  }

  tools.hidden = false;
  toggle.addEventListener("click", () =>
    expand(!toc.classList.contains("expanded")),
  );
  input.addEventListener("input", () => {
    search();
    expand(true);
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") reset();
    if (event.key === "Enter") toc.querySelector("a:not([hidden])")?.click();
  });
  document.querySelector(".guide").addEventListener("click", (event) => {
    const link = event.target.closest('a[href^="#"]');
    if (
      !link ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    )
      return;
    event.preventDefault();
    if (location.hash !== link.hash) history.pushState(null, "", link.hash);
    show(!link.closest(".tabs"));
  });
  window.addEventListener("popstate", () => show(true));
  for (const pre of document.querySelectorAll(".manual pre")) copyButton(pre);
  show(false);
}

if (document.getElementById("desktop")) {
  redirectSection();
  window.addEventListener("hashchange", redirectSection);
  desktopDemo();
}
if (document.querySelector("#workflow")) editorTour();
if (document.querySelector(".guide")) manual();
