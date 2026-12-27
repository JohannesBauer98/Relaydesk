"""Outbound operations shared by desktop workers and power brokers."""

from . import responses
from .responses import require
from .transport import Transport, RefuseRedirects as RefuseRedirects, origin as origin


class Api(Transport):
    def post(self, endpoint, payload):
        reply = super().post(endpoint, payload)
        require(isinstance(reply, dict))
        return reply

    def verify(self, platform, agent_version):
        reply = self.post("verify", {"platform": platform, "agent_version": agent_version})
        if "compatible" not in reply:
            require(reply.get("verified") is True)
            return None  # Older console only checked platform and credentials.
        match = reply["compatible"]
        require(type(match) is bool and reply.get("verified") is match)
        return match

    def claim(self, payload):
        return responses.claim(self.post("claim", payload))

    def heartbeat(self, auth):
        cancel = self.post("heartbeat", auth).get("cancel")
        require(type(cancel) is bool)
        return cancel

    def step(self, payload):
        return responses.step(self.post("step", payload))

    def report_action(self, payload):
        require(self.post("action", payload).get("ok") is True)

    def pause(self, auth, result, image):
        status = self.post("pause", {**auth, "result": result, "image": image}).get("status")
        require(status in ("awaiting_approval", "failed"))
        return status

    def continuation(self, auth):
        reply = self.post("continuation", auth)
        require(reply.get("status") in ("running", "waiting", "stopped"))
        require(type(reply.get("cleanup_only", False)) is bool)
        require(not reply.get("cleanup_only") or reply["status"] == "running")
        if reply["status"] == "running":
            require(type(reply.get("timeout")) is int and 0 < reply["timeout"] <= 1800)
        return reply

    def finish(self, payload):
        status = self.post("finish", payload).get("status")
        require(status in ("failed", "pending", "succeeded"))
        return status

    def poll_host(self, targets, receipts):
        reply = self.post("host", {"targets": targets, "receipts": receipts})
        return responses.commands(reply, targets)
