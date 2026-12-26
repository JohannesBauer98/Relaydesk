// All examples run locally. No credentials, storage or network calls.
const german = document.documentElement.lang === "de";
const localize = (de, en) => (german ? de : en);

// Bookmarks from the single-page site may still point to the old sections.
function redirectSection() {
  if (location.hash === "#downloads")
    location.replace(localize("/", "/en/") + "downloads/" + location.search);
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

// Reveal bookmarked releases on arrival and when navigating between versions.
function revealRelease() {
  const release = document.getElementById(location.hash.slice(1));
  if (release?.matches(".history details")) release.open = true;
}
window.addEventListener("hashchange", revealRelease);
revealRelease();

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
  const stage = desktop.querySelector(".cu-stage");
  const fields = desktop.querySelectorAll("[data-field]");
  const examples = [...document.querySelectorAll("[data-example]")];
  const steps = [...desktop.querySelectorAll(".cu-steps button")];
  const icons = steps.map((button) =>
    button.querySelector("use").getAttribute("href"),
  );
  const actions = desktop.querySelector(".cu-opts");
  const play = document.getElementById("cu-play");
  const startLabel = play.textContent.trim();
  const review = steps.length - 1;
  const invoice = examples.find(
    (button) => button.dataset.example === "invoice",
  );
  let selected;
  // The invoice is the static preview, including when scripting is disabled.
  for (const field of fields) {
    invoice.setAttribute("data-" + field.dataset.field, field.textContent);
  }

  let step = 1;
  let timer;
  function show(index, mode = "idle", decision = "pending") {
    clearTimeout(timer);
    step = index;
    const running = mode === "playing" && step < review;
    const finished = step === review;
    play.dataset.mode = running ? "playing" : finished ? "finished" : mode;
    play.querySelector("span").textContent = running
      ? localize("Pausieren", "Pause")
      : finished
        ? localize("Erneut abspielen", "Play again")
        : mode === "paused"
          ? localize("Fortsetzen", "Resume")
          : startLabel;
    play
      .querySelector("use")
      .setAttribute(
        "href",
        running ? "#icon-pause" : finished ? "#icon-undo" : "#icon-play",
      );
    steps.forEach((button, i) => {
      button.setAttribute("aria-pressed", i === step);
      button.classList.toggle("done", i < step);
      button
        .querySelector("use")
        .setAttribute("href", i < step ? "#icon-approve" : icons[i]);
      document.getElementById(button.getAttribute("aria-controls")).hidden =
        i !== step;
    });
    desktop
      .querySelector("#cu-query")
      .classList.toggle("typing", running && step === 1);
    const decided = decision !== "pending";
    for (const state of desktop.querySelectorAll("#cu-review [id]")) {
      state.hidden = state.id !== decision;
    }
    for (const button of actions.children) {
      button.hidden = (button.dataset.show === "pending") !== decided;
    }
    steps[review].querySelector("strong").textContent = decided
      ? document.getElementById(decision).querySelector("h3").textContent
      : selected.dataset.review;
    steps[review].querySelector("small").textContent = decided
      ? localize("Entscheidung protokolliert", "Decision recorded")
      : selected.dataset.reviewNote;

    const params = new URLSearchParams();
    if (selected !== invoice) params.set("example", selected.dataset.example);
    if (decided) params.set("decision", decision);
    else if (step !== 1) params.set("step", step);
    languageLinks(params.size ? `?${params}` : "");
    if (running) timer = setTimeout(() => show(step + 1, "playing"), 3100);
  }

  function select(button) {
    selected = button;
    desktop.dataset.kind = button.dataset.example;
    for (const option of examples)
      option.setAttribute("aria-pressed", option === button);
    for (const field of fields) {
      field.textContent = button.getAttribute("data-" + field.dataset.field);
    }
  }

  const query = new URLSearchParams(location.search);
  select(
    examples.find(
      (button) => button.dataset.example === query.get("example"),
    ) || invoice,
  );
  const decision = query.get("decision");
  const requested = Number(query.get("step") ?? 1);
  if (["approved", "rejected"].includes(decision))
    show(review, "idle", decision);
  else show(Number.isInteger(requested) && steps[requested] ? requested : 1);

  play.hidden = false;
  play.addEventListener("click", () => {
    if (play.dataset.mode === "playing") return show(step, "paused");
    show(play.dataset.mode === "paused" ? step : 0, "playing");
    stage.scrollIntoView({ block: "nearest" });
  });
  steps.forEach((button, index) => {
    button.disabled = false;
    button.addEventListener("click", () => {
      show(index);
      stage.scrollIntoView({ block: "nearest" });
    });
  });
  for (const button of examples) {
    button.disabled = false;
    button.addEventListener("click", () => {
      select(button);
      show(1);
      desktop.scrollIntoView({ block: "nearest" });
    });
  }
  actions.addEventListener("click", (event) => {
    const active = event.target.closest("[data-show]")?.dataset.show;
    if (!active) return;
    show(review, "idle", active);
    actions
      .querySelector("button:not([hidden])")
      .focus({ preventScroll: true });
  });
}

function ticketDemo() {
  const demo = document.querySelector(".ticket-demo");
  const [next, decline] = demo.querySelectorAll("button");
  const steps = demo.querySelectorAll("li");
  const team = demo.querySelector(".ticket-team strong");
  const status = demo.querySelector("[role=status]");
  const initialTeam = team.textContent;
  const billing = localize("Buchhaltung", "Billing");
  const states = {
    start: [0, initialTeam, status.textContent, next.textContent],
    review: [
      1,
      billing,
      localize("Vorschlag wegen doppelter Abbuchung. Noch nicht gespeichert.",
        "Suggested because of the duplicate charge. Not saved yet."),
      localize("Zuweisung freigeben", "Approve assignment"),
    ],
    saved: [
      2,
      billing,
      localize("Zuweisung gespeichert. Keine Antwort gesendet.",
        "Assignment saved. No reply sent."),
    ],
    declined: [
      2,
      initialTeam,
      localize("Abgelehnt. Das Ticket bleibt unverändert.",
        "Declined. The ticket is unchanged."),
    ],
  };
  function render(state) {
    const [active, value, message, label] = states[state];
    demo.dataset.state = state;
    steps.forEach((item, index) => {
      if (index === active) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
    steps[2].textContent = state === "declined"
      ? localize("Zuweisung abgelehnt", "Assignment declined")
      : state === "saved"
        ? localize("Zuweisung gespeichert", "Assignment saved")
        : localize("Zuweisung bestätigen", "Confirm assignment");
    team.textContent = value;
    status.textContent = message;
    next.textContent = label || localize("Zurück zum Start", "Reset demo");
    decline.hidden = state !== "review";
  }
  next.hidden = false;
  next.addEventListener("click", () => {
    const state = demo.dataset.state;
    render(state === "start" ? "review" : state === "review" ? "saved" : "start");
  });
  decline.addEventListener("click", () => {
    render("declined");
    next.focus({ preventScroll: true });
  });
  render("start");
}

function editorTour() {
  const editor = document.getElementById("editor");
  function revealEditor() {
    if (location.hash === "#editor") editor.open = true;
  }
  window.addEventListener("hashchange", revealEditor);
  revealEditor();
  const shot = editor.querySelector(".shot");
  const stages = [...document.querySelectorAll(".stages section")];
  const image = shot.querySelector("img");
  const title = image.alt;
  function show(index) {
    shot.dataset.view = index;
    stages.forEach((stage, i) => {
      stage.querySelector("button").setAttribute("aria-pressed", index === i);
      stage.querySelector("p").hidden = index !== i;
    });
    image.alt = title + " · " + stages[index].querySelector("h3").textContent;
  }
  stages.forEach((stage, index) => {
    const heading = stage.querySelector("h3");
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
  bar.append(pre.dataset.shell || "Terminal", button);
  pre.replaceWith(block);
  block.append(bar, pre);
  enableCopy(button, pre);
}

function enableCopy(button, source) {
  const label = button.lastChild;
  const original = label.textContent;
  button.hidden = false;
  button.setAttribute("aria-live", "polite");
  let timer;
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(source.textContent);
      label.textContent = localize("Kopiert", "Copied");
    } catch {
      const selection = getSelection();
      selection.selectAllChildren(source);
      label.textContent = localize(
        "Markiert · Strg/⌘ + C",
        "Selected · Ctrl/⌘ + C",
      );
    }
    clearTimeout(timer);
    timer = setTimeout(() => {
      label.textContent = original;
    }, 2500);
  });
}

function setupHandoff(ai) {
  const icons = {
    '.tabs a[href="#ai-setup"]': "M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5",
    '.tabs a[href="#ai-server"]': "M2 3h20v7H2z M2 14h20v7H2z M6 6h1 M6 17h1",
    '.tabs a[href="#ai-desktop"]': "M2 3h20v14H2z M12 17v4 M7 21h10",
    ".handoff strong": "M8 5H4v17h16V5h-4 M8 2h8v5H8z",
    ".primary": "M8 8h13v13H8z M4 16H2V2h14v2",
    ".btn:not(.primary)": "M10 7l3-3a5 5 0 017 7l-3 3 M14 17l-3 3a5 5 0 01-7-7l3-3 M8 16l8-8",
    ".ai-safety": "M12 2l9 4v5q0 7-9 11Q3 18 3 11V6z M8 12l3 3 5-6",
  };
  for (const [selector, path] of Object.entries(icons)) {
    for (const element of ai.querySelectorAll(selector)) {
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", "0 0 24 24");
      svg.setAttribute("aria-hidden", "true");
      const line = document.createElementNS(svg.namespaceURI, "path");
      line.setAttribute("d", path);
      svg.append(line);
      element.prepend(svg);
    }
  }
  for (const panel of ai.querySelectorAll(".handoff")) {
    enableCopy(panel.querySelector(".primary"), panel.querySelector(".prompt"));
    enableCopy(panel.querySelector(".btn:not(.primary)"), panel.querySelector(".prompt span"));
  }
}

function guideScreenshots() {
  const viewer = document.createElement("dialog");
  viewer.className = "screenshot";
  viewer.setAttribute("aria-label", localize("Bildschirmaufnahme", "Screenshot"));
  const close = document.createElement("button");
  close.textContent = localize("Schließen ×", "Close ×");
  close.addEventListener("click", () => viewer.close());
  const frame = document.createElement("div");
  frame.tabIndex = 0;
  viewer.append(close, frame);
  document.body.append(viewer);
  window.addEventListener("popstate", () => viewer.close());

  for (const image of document.querySelectorAll(".manual figure img")) {
    const expand = document.createElement("button");
    expand.setAttribute("aria-haspopup", "dialog");
    expand.title = localize("Bild vergrößern", "Enlarge image");
    expand.setAttribute("aria-label", expand.title + " · " + image.alt);
    expand.addEventListener("click", () => {
      frame.replaceChildren(image.cloneNode());
      viewer.showModal();
      frame.scrollTo(0, 0);
    });
    image.replaceWith(expand);
    expand.append(image);
  }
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
  const ai = document.getElementById("ai");
  setupHandoff(ai);
  guideScreenshots();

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
      if (chapter === ai) {
        for (const detail of ai.querySelectorAll("[data-scope]")) {
          detail.hidden = selected.id !== "ai-setup" && selected.id !== "ai-" + detail.dataset.scope;
        }
      }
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
if (document.querySelector("#workflow")) {
  ticketDemo();
  editorTour();
}
if (document.querySelector(".guide")) manual();
