"""Local operator command. Never expose the cross-workspace buffer over HTTP."""

import json
from collections import Counter

from relaydesk_diagnostics import event, start
from relaydesk_diagnostics.export import local_rows, parse

if __name__ == "__main__":
    start("app")
    event("EXPORT_REQUESTED", phase="support")
    for source in ("app", "migrate"):
        counts = Counter()
        for row in parse(local_rows(source), {source}, counts):
            print(json.dumps(row))
        if counts["invalid"]:
            event("DROPPED", "WARN", count=counts["invalid"])
