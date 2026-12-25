import sys

from .cli.commands import main

if __name__ == "__main__":
    from relaydesk_diagnostics import event, start

    if sys.argv[1:2] != ["diagnostics"]:
        start("agent")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        event("INTERNAL_ERROR", "FATAL", exc=exc)
        sys.exit("Agent stopped unexpectedly. Review local diagnostics.")
