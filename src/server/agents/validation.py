import re

from fastapi import HTTPException


def validate_paths(paths, platforms):
    if paths is None:
        return
    if set(paths) != platforms:
        raise HTTPException(
            422,
            "Specify apps for every selected computer platform on a Computer Use skill.",
        )
    for platform, entries in paths.items():
        seen = set()
        for path in entries:
            windows = platform == "windows"
            if windows:
                valid = re.fullmatch(r'[A-Za-z]:\\[^<>:"/|?*]+\.exe', path, re.I)
                parts = path[3:].split("\\")
            else:
                valid = path.startswith("/") and (
                    platform != "macos" or path.endswith(".app")
                )
                parts = path[1:].split("/")
            key = path.casefold() if windows else path
            if (
                not valid
                or not path.isprintable()
                or key in seen
                or any(
                    p in ("", ".", "..")
                    or p != p.strip()
                    or (windows and p.endswith("."))
                    for p in parts
                )
            ):
                raise HTTPException(
                    422, f"Use unique absolute local app paths for {platform}."
                )
            seen.add(key)
