import base64
import os

from .base import Remote, field


class Redfish(Remote):
    fields = {"host", "system", "credentials_env", "ca_file"}
    port = 443
    actions = ("start",)

    def __init__(self, config):
        super().__init__(config)
        self.path = "/redfish/v1/Systems/" + field(config, "system")
        self.credentials_env = field(config, "credentials_env")

    def _headers(self):
        creds = base64.b64encode(os.environ[self.credentials_env].encode()).decode()
        return {"Authorization": "Basic " + creds, "Content-Type": "application/json"}

    def status(self):
        data = self._request("GET", self.path, self._headers())
        return {
            "On": "running",
            "Off": "off",
            "PoweringOn": "transitioning",
            "PoweringOff": "transitioning",
        }.get(data.get("PowerState"), "unknown")

    def _perform(self, action):
        self._request(
            "POST",
            self.path + "/Actions/ComputerSystem.Reset",
            self._headers(),
            b'{"ResetType":"On"}',
        )
