from . import base
from .base import LocalVM


class Libvirt(LocalVM):
    def status(self):
        info = base.run("virsh", "dominfo", self.vm)
        values = {
            k.strip(): v.strip()
            for k, v in (s.split(":", 1) for s in info.splitlines() if ":" in s)
        }
        if values.get("State") == "shut off":
            return {"yes": "suspended", "no": "off"}.get(
                values.get("Managed save"), "unknown"
            )
        return "running" if values.get("State") == "running" else "unknown"

    def _perform(self, action):
        op = {"resume": "start", "suspend": "managedsave"}.get(action, action)
        base.run("virsh", op, self.vm)
