"""One-way Agent Skills export. Only database IDs determine paths."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path("/app/skills")


def write_skill(row):
    name = f"skill-{row['id']}"
    folder = ROOT / name
    folder.mkdir(exist_ok=True)
    description = row["description"] or f"Use for {row['name']}."
    content = (
        f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n"
        f"{row['instructions']}\n"
    )
    with NamedTemporaryFile(dir=folder, delete=False, encoding="utf-8", mode="w") as f:
        temp = Path(f.name)
        try:
            f.write(content)
            f.flush()
            temp.replace(folder / "SKILL.md")
        finally:
            temp.unlink(missing_ok=True)


def remove_skill(sid):
    folder = ROOT / f"skill-{sid}"
    (folder / "SKILL.md").unlink(missing_ok=True)
    if folder.exists() and not any(folder.iterdir()):
        folder.rmdir()


def rebuild(c):
    # Recover interrupted transactions and export pre-upgrade rows.
    c.execute("LOCK TABLE skills IN SHARE MODE")
    rows = c.execute("SELECT * FROM skills").fetchall()
    for row in rows:
        write_skill(row)
    live = {row["id"] for row in rows}
    for folder in ROOT.glob("skill-*"):
        suffix = folder.name[6:]
        if suffix.isdecimal() and int(suffix) not in live:
            remove_skill(int(suffix))
