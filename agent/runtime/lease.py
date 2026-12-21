import threading
import time

from relaydesk_client.errors import Stop


class Lease:
    def __init__(self, api, job, stop_file):
        self.api = api
        self.tracing = job.get("trace_actions", False)
        self.auth = {"id": job["id"], "lease": job["lease"]}
        self.deadline = time.monotonic() + job["timeout"]
        self.stop_file = stop_file
        self.halt = threading.Event()
        self.thread = threading.Thread(target=self.monitor, daemon=True)

    def report(self, phase, **fields):
        if self.tracing:
            receipt = self.api.post("action", {**self.auth, "phase": phase, **fields})
            if not isinstance(receipt, dict) or receipt.get("ok") is not True:
                raise Stop(
                    "Missing action acknowledgement. Check the run before retrying."
                )

    def check(self):
        if self.halt.is_set():
            raise Stop("Run cancelled or lease lost. Verify any partial changes.")
        if self.stop_file.exists():
            raise Stop("Local stop requested. Verify any partial changes.")
        if time.monotonic() >= self.deadline:
            raise Stop("Local deadline reached. Verify any partial changes.")

    def monitor(self):
        while not self.halt.wait(8):
            try:
                self.check()
                if self.api.post("heartbeat", self.auth).get("cancel") is not False:
                    self.halt.set()
            except Exception:  # noqa: BLE001 - any monitoring failure must halt input
                self.halt.set()

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.halt.set()
        self.thread.join(timeout=8)
