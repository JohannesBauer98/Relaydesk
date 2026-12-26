"""Generate public Markdown handoffs from the same examples as the operator guide."""

from pathlib import Path

from .changelog import REPO

SOURCE = Path(__file__).resolve().parents[2] / "docs/website/agents"
ORIGIN = "https://www.relaydesk.johannes-bauer.dev"
TOPICS = ("setup", "server", "desktop", "configuration", "troubleshooting")


def directory(lang, version):
    return "agents/" + ("de/" if lang == "de" else "") + f"v{version}/"


def documents(version, snippets):
    index = [f"# Relaydesk v{version}", "", "> Setup guides for AI assistants."]
    for lang in ("en", "de"):
        folder = directory(lang, version)
        release = f"{REPO}/releases/download/v{version}/"
        base = ORIGIN + "/" + folder
        docs = ORIGIN + ("/en/docs/" if lang == "en" else "/docs/")
        source = SOURCE / lang
        index.extend(["", "## English" if lang == "en" else "## Deutsch", ""])
        rules = (source / "instructions.md").read_text().strip()
        for topic in TOPICS:
            name = topic + ".md"
            template = (source / name).read_text()
            content = template.format(
                instructions=rules,
                version=version,
                base=base,
                docs=docs,
                release=release,
                package=f"{release}Relaydesk-v{version}",
                **snippets,
            )
            title = content.splitlines()[0].removeprefix("# ")
            index.append(f"- [{title}]({base}{name})")
            yield folder + name, content
            yield (Path(folder).parent / name).as_posix(), content
    yield "llms.txt", "\n".join(index) + "\n"
