import sys

from .cli.commands import main

if __name__ == "__main__":
    from relaydesk_diagnostics import event, start

    try:
        sys.exit(main(on_start=start))
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        event("INTERNAL_ERROR", "FATAL", exc=exc)
        sys.exit("Agent stopped unexpectedly. Check the local agent logs.")
