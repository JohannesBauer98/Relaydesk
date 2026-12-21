from . import base
from .base import Machine, field


class EC2(Machine):
    fields = {"region", "instance"}
    actions = ("start", "shutdown")

    def __init__(self, config):
        self.args = (
            "--region",
            field(config, "region"),
            "--instance-ids",
            field(config, "instance", r"i-(?:[a-f0-9]{8}|[a-f0-9]{17})"),
        )

    def status(self):
        state = base.run(
            "aws",
            "ec2",
            "describe-instances",
            *self.args,
            "--query",
            "Reservations[0].Instances[0].State.Name",
            "--output",
            "text",
        )
        return {
            "running": "running",
            "stopped": "off",
            "pending": "transitioning",
            "stopping": "transitioning",
        }.get(state, "unknown")

    def _perform(self, action):
        op = "start-instances" if action == "start" else "stop-instances"
        base.run("aws", "ec2", op, *self.args)
