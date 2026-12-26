"""Build the two operator guides from tracked prose and tested command examples."""

import re
from copy import deepcopy
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET

from . import agent_guides
from .changelog import REPO, SITE, page_shell

# Release preparation stages new versioned pages in a temporary directory.
# Always read the supporting guides from the same checkout as this script.
ROOT = Path(__file__).resolve().parents[2]


def commands(path, first_line):
    """Select a specific fenced command by its first line, never its position."""
    blocks = re.findall(r"^```\w*\n(.*?)\n```", (ROOT / path).read_text(), re.M | re.S)
    matches = [block for block in blocks if block.startswith(first_line)]
    if len(matches) != 1:
        raise ValueError(f"Check guide example in {path}: {first_line}")
    return matches[0]


def examples():
    native = "apps/agent/native/README.md"
    cli = "apps/agent/README.md"
    venv = "python3.12 -m venv .venv-agent"
    windows = "py -3.12 -m venv .venv-agent"
    setup, check = commands("README.md", "docker compose version").split(
        "\ndocker compose ps -a\n"
    )
    return {
        "setup": setup,
        "check": "docker compose ps -a\n" + check,
        "worker": commands(native, venv),
        "macos": commands(native, "apps/agent/native/macos/check.sh"),
        "linux": commands(native, "mkdir dist/Relaydesk"),
        "windows": commands("apps/agent/native/windows/README.md", windows),
        "cli": commands(cli, venv),
        "powershell": commands(cli, windows),
        "backup": commands("docs/operations/operations.md", "umask 077"),
        "proxy": commands("docs/operations/operations.md", "relaydesk.example.com {"),
        "hook": commands("README.md", "python3 scripts/trigger.py "),
        "logs": commands("docs/operations/diagnostics.md", "docker compose ps -a"),
        "controls": commands("docs/operations/controls.md", "RELAYDESK_CONTROLS="),
    }


def guide(prefix, version, snippets):
    lang = "en" if prefix else "de"
    source = (ROOT / f"docs/website/{lang}.html").read_text()
    agents = agent_guides.directory(lang, version)
    source = source.replace("{agents}", f"{agent_guides.ORIGIN}/{agents}")
    source = source.replace("{version}", version)
    source = source.replace("{source}", f"{REPO}/blob/v{version}/")
    source = source.replace("{home}", f"/{prefix}")
    source = source.replace(
        "{package}", f"{REPO}/releases/download/v{version}/Relaydesk-v{version}"
    )
    guide = ET.fromstring(source)
    choices = guide.find(".//article[@id='ai']/div")
    panel = choices.find("div")
    choices.remove(panel)
    for task in choices:
        name = task.get("id").removeprefix("ai-")
        url = f"{agent_guides.ORIGIN}/{agents}{name}.md"
        ET.SubElement(task, "h3").text = task.get("data-tab")
        card = deepcopy(panel)
        prompt = card.find("p")
        prompt.text = task.attrib.pop("data-prompt") + "\n"
        prompt.find("span").text = url
        card.find("div/a").set("href", url)
        task.append(card)
    for term in guide.iter("dt"):
        term.set("id", "ref-" + term.text.split()[0].lstrip("-"))
    chapters = guide.findall("section/article")
    ids = [chapter.attrib["id"] for chapter in chapters]
    structure = [
        (node.tag, node.get("id"), node.get("data-example"))
        for node in guide.iter()
        if node.tag in ("section", "article", "pre", "dt") or node.get("data-tab")
    ]
    for pre in guide.iter("pre"):
        if key := pre.get("data-example"):
            pre.text = snippets[key]
    title, description, search, contents, more = (
        (
            "Relaydesk documentation · Server, agents and workflows",
            "Set up Docker Compose, connect desktop agents, configure workflows and troubleshoot Relaydesk.",
            "Search docs",
            "Chapters",
            "Next",
        )
        if prefix
        else (
            "Relaydesk Dokumentation · Server, Agenten und Workflows",
            "Richte Docker Compose ein, verbinde Desktop-Agenten, konfiguriere Workflows und behebe Fehler in Relaydesk.",
            "Doku durchsuchen",
            "Kapitel",
            "Weiter",
        )
    )
    head, footer = page_shell(prefix, "docs", title, description)
    nav = []
    articles = []
    for group in guide:
        label = escape(group.attrib["data-group"])
        nav.append(f"<section><h2>{label}</h2>")
        for chapter in group:
            key = chapter.attrib["id"]
            index = ids.index(key)
            name = escape(chapter.attrib["data-label"])
            nav.append(f'<a href="#{key}">{name}</a>')
            trail = ET.Element("div", {"class": "trail"})
            trail.text = label
            ET.SubElement(trail, "span").text = f"v{version}"
            chapter.insert(0, trail)
            if index + 1 < len(ids):
                nxt = chapters[index + 1]
                ET.SubElement(
                    chapter, "a", {"class": "next", "href": "#" + nxt.attrib["id"]}
                ).text = more + " · " + nxt.attrib["data-label"]
            articles.append(ET.tostring(chapter, encoding="unicode", method="html"))
        nav.append("</section>")
    navigation = "\n".join(nav)
    body = "\n".join(articles)
    html = (
        head
        + f'''    <!-- Generated from docs/website by make sync-release -->
    <main class="guide wrap">
      <aside>
        <div class="tools" hidden>
          <input type="search" aria-label="{search}" placeholder="{search}"/>
          <button aria-controls="chapters" aria-expanded="false">{contents}</button>
        </div>
        <nav id="chapters" aria-label="{contents}">
{navigation}
          <p role="status" hidden></p>
        </nav>
      </aside>
      <div class="manual">
{body}
      </div>
    </main>
'''
        + footer
    )
    return html, structure


def sync_guides(version, write=False):
    snippets = examples()
    german, structure = guide("", version, snippets)
    english, translated = guide("en/", version, snippets)
    if structure != translated:
        raise ValueError("Check guide translation, chapter IDs and command examples")
    pages = {"docs/index.html": german, "en/docs/index.html": english}
    pages.update(agent_guides.documents(version, snippets))
    for route, html in pages.items():
        path = SITE / route
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(html)
        elif not path.exists() or path.read_text() != html:
            raise ValueError(f"{path} is stale. Run make sync-release")
