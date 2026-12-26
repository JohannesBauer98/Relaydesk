# Full setup for Relaydesk v{version}

{instructions}

1. Ask whether the server and desktop share a machine. Confirm the OS of each. For an existing installation, stop before upgrades or reinitialization. Check the version and [backup procedure]({docs}#updates).
2. Follow [server installation]({base}server.md) on the Docker host. Continue only after a healthy API and operator confirmation of the password change.
3. Review [configuration]({base}configuration.md). For a separate desktop, require a trusted HTTPS origin reachable there before registration.
4. Follow [desktop setup]({base}desktop.md) on the target machine. Verify the registration and agreed app access with the worker stopped.
5. Summarize server health, sign-in, connection verification, allowed apps and outstanding permissions. A verified connection does not prove a live workflow works. On failure, stop at the failed step and use [troubleshooting]({base}troubleshooting.md).
