import base64
import os

from .base import Remote, field


class VSphere(Remote):
    fields = {"host", "vm", "credentials_env", "ca_file"}
    port = 443

    def __init__(self, config):
        super().__init__(config)
        self.path = "/api/vcenter/vm/" + field(config, "vm", r"vm-[0-9]+")
        self.credentials_env = field(config, "credentials_env")

    def _call(self, method, path):
        creds = base64.b64encode(os.environ[self.credentials_env].encode()).decode()
        token = self._request(
            "POST", "/api/session", {"Authorization": "Basic " + creds}
        )
        headers = {"vmware-api-session-id": token}
        try:
            return self._request(method, self.path + path, headers)
        finally:
            self._request("DELETE", "/api/session", headers)

    def status(self):
        state = self._call("GET", "/power")["state"]
        return {
            "POWERED_ON": "running",
            "POWERED_OFF": "off",
            "SUSPENDED": "suspended",
        }.get(state, "unknown")

    def _perform(self, action):
        path = {
            "start": "/power?action=start",
            "resume": "/power?action=start",
            "shutdown": "/guest/power?action=shutdown",
            "suspend": "/power?action=suspend",
        }
        self._call("POST", path[action])
