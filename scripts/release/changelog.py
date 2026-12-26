"""Generate both static changelog pages from the release notes using only stdlib."""

import re
from datetime import date
from html import escape
from pathlib import Path

REPO = "https://github.com/JohannesBauer98/Relaydesk"
SITE = Path("apps/website")
LINK = re.compile(r"\[([^\[\]]+)\]\(([\w./#-]+)\)")
HEADING = re.compile(
    r"\[(\d+\.\d+\.\d+)\]\(([^)]+)\) — (Public Beta · )?(\d{4}-\d{2}-\d{2})"
)


def sections(path):
    title, *entries = Path(path).read_text().strip().split("\n\n## ")
    if title != "# Changelog" or not entries:
        raise ValueError(f"Invalid changelog structure in {path}")
    for entry in entries:
        heading, _, body = entry.partition("\n\n")
        changes, *notes = body.split("\n\n")
        if not changes or any(
            not re.fullmatch(r"- \S.*", line) for line in changes.splitlines()
        ):
            raise ValueError(f"Expected release bullets for {heading}")
        if any("\n" in note or note.startswith(("#", "- ")) for note in notes):
            raise ValueError(f"Invalid upgrade note for {heading}")
        yield heading, changes.splitlines(), notes


def inline(text):
    # Only repository links and bold text are supported. Escape all author text.
    def link(match):
        label, target = match.groups()
        if (
            not target.startswith(("docs/", "apps/", "SECURITY.md", "README.md"))
            or ".." in target
        ):
            raise ValueError(f"Invalid changelog link: {target}")
        return f'<a href="{REPO}/blob/main/{target}">{label}</a>'

    html = LINK.sub(link, escape(text))
    if "](" in html:
        raise ValueError("Unsupported changelog link")
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", html)


def article(version, url, day, beta, latest, changes, notes, de):
    months = "Jan. Feb. März Apr. Mai Juni Juli Aug. Sep. Okt. Nov. Dez.".split()
    stamp = f"{day.day}. {months[day.month - 1]} {day.year}" if de else day.isoformat()
    badge = ("Aktuell" if de else "Latest") if latest else ""
    if beta:
        badge = " · ".join(filter(None, (badge, "Public Beta")))
    label = "Release auf GitHub" if de else "GitHub release"
    if "/tree/" in url:
        label = "Quellcode auf GitHub" if de else "Source on GitHub"
    badge_html = f"\n            <small>{badge}</small>" if badge else ""
    anchor = f"v{version}"
    items = "\n".join(f"              <li>{inline(line[2:])}</li>" for line in changes)
    guidance = "".join(f"\n            <p>{inline(note)}</p>" for note in notes)
    return f'''        <details id="{anchor}"{" open" if latest else ""}>
          <summary>
            <h2>{anchor}</h2>
            <time datetime="{day}">{stamp}</time>{badge_html}
          </summary>
          <div>
            <ul>
{items}
            </ul>{guidance}
            <a href="#{anchor}">{anchor}</a> · <a class="release-link" href="{url}">{label} ↗</a>
          </div>
        </details>'''


def page_shell(prefix, route, title, description):
    # Reuse the site's navigation, language switch, canonical URLs and legal links.
    home = (SITE / prefix / "index.html").read_text()
    head, body = home.split("    <main>")
    head = re.sub(r'    <link rel="stylesheet" href="/home\.css[^"]*" />\n', "", head)
    footer = body[body.index("    <footer") :]
    # Replace the home page metadata, including its software structured data.
    start = head.index("    <title>")
    end = head.index('    <link rel="icon"', start)
    head = (
        head[:start]
        + f'''    <title>{escape(title)}</title>
    <meta
      name="description"
      content="{escape(description)}"
    />
'''
        + head[end:]
    )
    head = re.sub(
        r'(href="https://www.relaydesk.johannes-bauer.dev/(?:en/)?)"',
        rf'\1{route}/"',
        head,
    )
    head = re.sub(r'(<a lang="\w+" href="/(?:en/)?)"', rf'\1{route}/"', head)
    head = head.replace(
        f'<a href="/{prefix}" aria-current="page">', f'<a href="/{prefix}">'
    ).replace(
        f'<a href="/{prefix}{route}/"', f'<a href="/{prefix}{route}/" aria-current="page"'
    )
    return head, footer


def page(prefix, articles):
    title, description = (
        (
            "Relaydesk changelog · Release notes and upgrades",
            "Explore Relaydesk releases by version, review new features and fixes, "
            "and find upgrade instructions and links to GitHub releases.",
        )
        if prefix
        else (
            "Relaydesk Changelog · Versionen und Updates",
            "Entdecke neue Funktionen und Fehlerbehebungen in jeder Relaydesk-Version "
            "mit Hinweisen zum Upgrade und Links zu den Releases auf GitHub.",
        )
    )
    head, footer = page_shell(prefix, "changelog", title, description)
    intro = (
        "Relaydesk releases, changes and upgrade instructions."
        if prefix
        else "Alle Versionen von Relaydesk mit Änderungen und Hinweisen zum Upgrade."
    )
    content = "\n".join(articles)
    return (
        head
        + f"""    <!-- Generated by make sync-release -->
    <main>
      <div class="hero">
        <div class="wrap history">
          <h1>Changelog</h1>
          <p>{intro}</p>
        </div>
      </div>
      <div class="wrap history">
{content}
      </div>
    </main>
"""
        + footer
    )


def structure(entry):
    return [
        [[target for _, target in LINK.findall(line)] for line in group]
        for group in entry[1:]
    ]


def sync_changelog(current, write=False):
    pages = {"en/": [], "": []}
    english = list(sections("CHANGELOG.md"))
    german = list(sections("CHANGELOG.de.md"))
    if len(english) != len(german):
        raise ValueError("Missing changelog translation")
    previous = None
    for en, de in zip(english, german):
        match = HEADING.fullmatch(en[0])
        if not match:
            raise ValueError(f"Invalid release heading: {en[0]}")
        version, url, beta, stamp = match.groups()
        number = tuple(map(int, version.split(".")))
        if (previous is None and version != current) or (
            previous and previous <= number
        ):
            raise ValueError(
                "Start CHANGELOG.md with VERSION and list newest releases first"
            )
        route = "tree" if version == "0.1.0" else "releases/tag"
        if url != f"{REPO}/{route}/v{version}":
            raise ValueError(f"Wrong release link for {version}")
        if de[0] != version or structure(en) != structure(de):
            raise ValueError(f"Check changelog translation for {version}")
        for prefix, entry in (("en/", en), ("", de)):
            pages[prefix].append(
                article(
                    version,
                    url,
                    date.fromisoformat(stamp),
                    beta,
                    version == current,
                    entry[1],
                    entry[2],
                    not prefix,
                )
            )
        previous = number
    for prefix, articles in pages.items():
        path = SITE / prefix / "changelog/index.html"
        html = page(prefix, articles)
        if write:
            path.parent.mkdir(exist_ok=True)
            path.write_text(html)
        elif not path.exists() or path.read_text() != html:
            raise ValueError(f"{path} is stale. Run make sync-release")
