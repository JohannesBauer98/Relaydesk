from .policy import KEYS


def _without_empty_modifiers(action):
    # The wire format permits null or empty modifier lists on pointer actions.
    if (
        isinstance(action, dict)
        and action.get("type") in ("click", "double_click", "move", "scroll")
        and action.get("keys") in (None, [])
    ):
        return {key: value for key, value in action.items() if key != "keys"}
    return action


def _shortcut(keys, modifier):
    if not modifier or not isinstance(keys, list) or len(keys) != 2:
        return False
    if not all(isinstance(k, str) and k.isascii() for k in keys):
        return False
    aliases = {"cmd": ("cmd", "command", "meta"), "ctrl": ("ctrl", "control")}
    return keys[0].lower() in aliases.get(modifier, ()) and keys[1].lower() in (
        "l",
        "n",
        "w",
        "a",
        "r",
        "f",
        "z",
    )


def _allowed(action: dict, width: int, height: int, modifier=None) -> bool:
    if not isinstance(action, dict):
        return False
    kind = action.get("type")
    if kind in ("wait", "screenshot"):
        return action.keys() == {"type"}
    if kind == "type":
        text = action.get("text")
        return (
            action.keys() == {"type", "text"}
            and isinstance(text, str)
            and 0 < len(text) <= 1000
            and text.isprintable()
        )
    if kind == "keypress":
        keys = action.get("keys")
        if _shortcut(keys, modifier):
            return action.keys() == {"type", "keys"}
        return (
            action.keys() == {"type", "keys"}
            and isinstance(keys, list)
            and len(keys) == 1
            and isinstance(keys[0], str)
            and keys[0].isascii()
            and keys[0].lower() in KEYS
        )
    fields = {"type", "x", "y"}
    for coord, limit in (("x", width), ("y", height)):
        n = action.get(coord)
        if type(n) is not int or not 0 <= n < limit:
            return False
    if kind == "click":
        return action.keys() == fields | {"button"} and action["button"] in (
            "left",
            "right",
        )
    if kind == "scroll":
        if action.keys() != fields | {"scroll_x", "scroll_y"}:
            return False
        return all(
            type(action[k]) is int and abs(action[k]) <= 4000
            for k in ("scroll_x", "scroll_y")
        )
    return kind in ("double_click", "move") and action.keys() == fields
