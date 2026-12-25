import threading
import time

from relaydesk_client.errors import Stop
from relaydesk_diagnostics import event


class Lease:
    def __init__(self, api, job, stop_file):
        self.api = api
        self.remaining_steps = job.get("remaining_steps", 30)
        self.loop_detection = job.get("loop_detection", 0)
        self.tracing = job.get("trace_actions", False)
        self.auth = {"id": job["id"], "lease": job["lease"]}
        self.deadline = time.monotonic() + job["timeout"]
        self.stop_file = stop_file
        self.halt = threading.Event()
        self.thread = threading.Thread(target=self.monitor, daemon=True)

    def report(self, phase, **fields):
        if self.tracing:
            self.api.report_action({**self.auth, "phase": phase, **fields})

    def check(self):
        if self.halt.is_set():
            event("LEASE_LOST", "ERROR", run=self.auth["id"])
            raise Stop("Run cancelled or lease lost. Verify any partial changes.")
        if self.stop_file.exists():
            event("STOP_REQUESTED", "WARN", run=self.auth["id"])
            raise Stop("Local stop requested. Verify any partial changes.")
        if time.monotonic() >= self.deadline:
            event("DEADLINE", "ERROR", run=self.auth["id"])
            raise Stop("Local deadline reached. Verify any partial changes.")

    def monitor(self):
        while not self.halt.wait(8):
            try:
                self.check()
                if self.api.heartbeat(self.auth) is not False:
                    self.halt.set()
            except Exception:  # noqa: BLE001 - any monitoring failure must halt input
                self.halt.set()

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.halt.set()
        self.thread.join(timeout=8)
