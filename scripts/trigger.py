"""Sign and submit a Relaydesk webhook without external dependencies."""

import argparse
import hmac
import json
import os
import time
import uuid
from getpass import getpass
from urllib import error, parse, request


def sign(secret, key, body, stamp=None):
    stamp = str(int(time.time()) if stamp is None else stamp)
    signed = (stamp + "." + key + ".").encode() + body
    return {
        "Content-Type": "application/json",
        "Idempotency-Key": key,
        "X-Relaydesk-Timestamp": stamp,
        "X-Relaydesk-Signature": hmac.digest(secret.encode(), signed, "sha256").hex(),
    }


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url", help="Full URL copied from the workflow's Trigger panel")
    parser.add_argument("input", help="Non-sensitive task parameter")
    parser.add_argument(
        "--key", default=str(uuid.uuid4()), help="Stable event id; reuse for retries"
    )
    args = parser.parse_args()
    url = parse.urlsplit(args.url)
    if not (
        url.scheme == "https"
        or (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1"))
    ):
        parser.error("Use HTTPS except for local testing")
    secret = os.environ.get("RELAYDESK_WEBHOOK_SECRET") or getpass("Webhook secret: ")
    body = json.dumps({"input": args.input}).encode()
    req = request.Request(
        args.url, data=body, headers=sign(secret.strip(), args.key, body)
    )
    print("Event:", args.key)
    try:
        with request.build_opener(NoRedirect).open(req, timeout=15) as result:
            run = json.load(result)
            print("Run", run["id"], run["status"])
    except error.HTTPError as ex:
        raise SystemExit(
            f"Rejected (HTTP {ex.code}). Check the webhook, key, clock and input."
        ) from None


if __name__ == "__main__":
    main()
