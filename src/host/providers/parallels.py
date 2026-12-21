from . import base
from .base import LocalVM


class Parallels(LocalVM):
    def status(self):
        # Include stopped and suspended VMs, matching only the approved UUID.
        listing = base.run("prlctl", "list", "-a", "--no-header", "-o", "uuid,status")
        state = "unknown"
        for line in listing.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0].strip("{}").lower() == self.vm:
                state = parts[1]
                break
        return {
            "stopped": "off",
            "running": "running",
            "suspended": "suspended",
            "paused": "suspended",
        }.get(state.lower(), "unknown")

    def _perform(self, action):
        base.run("prlctl", "stop" if action == "shutdown" else action, self.vm)
