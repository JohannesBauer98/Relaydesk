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


SHORTCUTS = frozenset({"l", "n", "w", "a", "r"})


def shortcut_key(keys, modifier):
    if not isinstance(keys, list) or len(keys) != 2:
        return None
    if not all(isinstance(k, str) and k.isascii() for k in keys):
        return None
    aliases = {"cmd": ("cmd", "command", "meta"), "ctrl": ("ctrl", "control")}
    if keys[0].lower() in aliases.get(modifier, ()) and keys[1].lower() in SHORTCUTS:
        return keys[1].lower()
    return None


def validate(action, width, height, modifier=None):
    kind = action["type"]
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
        if action.keys() != {"type", "keys"}:
            raise Stop("Invalid key action.")
        if shortcut_key(keys, modifier):
            return
        if (
            not isinstance(keys, list)
            or len(keys) != 1
            or not isinstance(keys[0], str)
            or keys[0].lower() not in KEYS
        ):
            raise Stop("Blocked keyboard shortcut.")
        return
    if kind not in ("click", "double_click", "move", "scroll"):
        raise Stop("Unsupported action.")
    for value, limit in ((action["x"], width), (action["y"], height)):
        if type(value) is not int or not 0 <= value < limit:
            raise Stop("Blocked out-of-window pointer action.")
    if kind == "click" and action.get("button", "left") not in ("left", "right"):
        raise Stop("Unsupported mouse button.")
    if kind == "scroll":
        for delta in (action["scroll_x"], action["scroll_y"]):
            if type(delta) is not int or abs(delta) > 4096:
                raise Stop("Scroll out of bounds.")
