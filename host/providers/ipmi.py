import os

from . import base
from .base import Machine, field


class IPMI(Machine):
    fields = {"host", "username", "password_env"}
    actions = ("start",)

    def __init__(self, config):
        self.args = (
            "ipmitool",
            "-I",
            "lanplus",
            "-C",
            "17",
            "-L",
            "OPERATOR",
            "-H",
            field(config, "host"),
            "-U",
            field(config, "username"),
            "-E",
            "chassis",
            "power",
        )
        self.password_env = field(config, "password_env")

    def _call(self, op):
        password = os.environ[self.password_env]
        if not password:
            raise ValueError("Missing IPMI password")
        return base.run(
            *self.args, op, IPMITOOL_PASSWORD=password, IPMI_PASSWORD=password
        )

    def status(self):
        return {"Chassis Power is on": "running", "Chassis Power is off": "off"}.get(
            self._call("status"), "unknown"
        )

    def _perform(self, action):
        self._call("on")
