import json
import subprocess

from . import base
from .base import Machine, field


class Tart(Machine):
    fields = {"name"}
    actions = ("start", "resume", "suspend")

    def __init__(self, config):
        self.vm = field(config, "name")
        self.process = None

    def status(self):
        state = json.loads(base.run("tart", "get", self.vm, "--format", "json"))[
            "State"
        ]
        return {"running": "running", "stopped": "off", "suspended": "suspended"}.get(
            state, "unknown"
        )

    def _perform(self, action):
        if action == "suspend":
            base.run("tart", "suspend", self.vm)
            return
        if self.process is not None and self.process.poll() is None:
            raise RuntimeError("Tart already starting")
        # tart run owns the VM for its entire lifetime. It is not a one-shot CLI.
        self.process = subprocess.Popen(
            ["tart", "run", self.vm, "--no-graphics", "--suspendable"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            self.process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            return
        raise RuntimeError("Tart exited during startup")
