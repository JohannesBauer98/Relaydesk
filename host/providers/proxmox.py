import os

from .base import Remote, field


class Proxmox(Remote):
    fields = {"host", "node", "vmid", "token_env", "ca_file"}
    port = 8006

    def __init__(self, config):
        super().__init__(config)
        node = field(config, "node")
        vm = field(config, "vmid", r"[1-9][0-9]{2,8}")
        self.path = f"/api2/json/nodes/{node}/qemu/{vm}/status/"
        self.token_env = field(config, "token_env")

    def _call(self, method, op):
        headers = {"Authorization": "PVEAPIToken=" + os.environ[self.token_env]}
        return self._request(method, self.path + op, headers)["data"]

    def status(self):
        data = self._call("GET", "current")
        if data.get("lock"):
            return "suspended" if data["lock"] == "suspended" else "transitioning"
        return {"running": "running", "stopped": "off", "paused": "suspended"}.get(
            data.get("qmpstatus", data["status"]), "unknown"
        )

    def _perform(self, action):
        self._call("POST", action)
