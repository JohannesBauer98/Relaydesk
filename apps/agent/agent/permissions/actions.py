from relaydesk_client.errors import Stop

KEYS = {
    key.lower(): key
    for key in (
        "ArrowUp",
        "ArrowDown",
        "ArrowLeft",
        "ArrowRight",
        "Enter",
        "Tab",
        "Backspace",
        "Home",
        "End",
        "Escape",
        "PageUp",
        "PageDown",
        "Space",
    )
}
KEYS.update(
    {
        "up": "ArrowUp",
        "down": "ArrowDown",
        "left": "ArrowLeft",
        "right": "ArrowRight",
        "return": "Enter",
    }
)


SHORTCUTS = frozenset({"l", "n", "w", "a", "r", "f", "z"})


def shortcut_key(keys, modifier):
    if not isinstance(keys, list) or len(keys) != 2:
        return None
    if not all(isinstance(k, str) and k.isascii() for k in keys):
        return None
    aliases = {"cmd": ("cmd", "command", "meta"), "ctrl": ("ctrl", "control")}
    if keys[0].lower() in aliases.get(modifier, ()) and keys[1].lower() in SHORTCUTS:
        return keys[1].lower()
    return None


FIELDS = {
    "wait": {"type"},
    "screenshot": {"type"},
    "type": {"type", "text"},
    "keypress": {"type", "keys"},
    "click": {"type", "x", "y", "button"},
    "double_click": {"type", "x", "y"},
    "move": {"type", "x", "y"},
    "scroll": {"type", "x", "y", "scroll_x", "scroll_y"},
}


def validate(action, width, height, modifier=None):
    kind = action.get("type") if isinstance(action, dict) else None
    if not isinstance(kind, str) or action.keys() != FIELDS.get(kind):
        raise Stop("Invalid action fields.")
    if kind in ("wait", "screenshot"):
        return
    if kind == "type":
        text = action["text"]
        if (
            not isinstance(text, str)
            or not text.isprintable()
            or not (1 <= len(text) <= 1000)
        ):
            raise Stop("Blocked invalid text input.")
        return
    if kind == "keypress":
        keys = action.get("keys")
        if shortcut_key(keys, modifier):
            return
        if (
            not isinstance(keys, list)
            or len(keys) != 1
            or not isinstance(keys[0], str)
            or not keys[0].isascii()
            or keys[0].lower() not in KEYS
        ):
            raise Stop("Blocked keyboard shortcut.")
        return
    for value, limit in ((action["x"], width), (action["y"], height)):
        if type(value) is not int or not 0 <= value < limit:
            raise Stop("Blocked out-of-window pointer action.")
    if kind == "click" and action["button"] not in ("left", "right"):
        raise Stop("Unsupported mouse button.")
    if kind == "scroll":
        for delta in (action["scroll_x"], action["scroll_y"]):
            if type(delta) is not int or abs(delta) > 4000:
                raise Stop("Scroll out of bounds.")
