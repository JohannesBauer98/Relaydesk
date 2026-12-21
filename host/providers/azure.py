import json
import os
import uuid

from . import base
from .base import Machine, field


class Azure(Machine):
    fields = {"subscription", "group", "name"}
    actions = ("start", "shutdown")

    def __init__(self, config):
        self.args = (
            "--subscription",
            str(uuid.UUID(field(config, "subscription"))),
            "--resource-group",
            field(config, "group"),
            "--name",
            field(config, "name"),
            "--only-show-errors",
        )
        self.cli = "az.cmd" if os.name == "nt" else "az"

    def status(self):
        result = json.loads(
            base.run(
                self.cli, "vm", "get-instance-view", *self.args, "--output", "json"
            )
        )
        for item in result["instanceView"]["statuses"]:
            if item["code"].startswith("PowerState/"):
                return {
                    "running": "running",
                    "stopped": "off",
                    "deallocated": "off",
                    "starting": "transitioning",
                    "deallocating": "transitioning",
                    "stopping": "transitioning",
                }.get(item["code"].split("/")[1], "unknown")
        return "unknown"

    def _perform(self, action):
        op = "start" if action == "start" else "deallocate"
        base.run(self.cli, "vm", op, *self.args, "--no-wait")
