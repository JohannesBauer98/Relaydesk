# Full setup for Relaydesk v0.2.6

Confirm the target machine, installed version and requested scope. Explain the plan and ask before changes. If access or permission is missing, give the operator the next local step and wait. Never read or request secrets, environment file contents, screenshots or raw logs. Pause while the operator enters credentials locally. Do not start polling, run workflows or make paid calls. Report verified results separately from pending steps.

1. Ask whether the server and desktop share a machine. Confirm the OS of each. For an existing installation, stop before upgrades or reinitialization. Check the version and [backup procedure](https://www.relaydesk.johannes-bauer.dev/en/docs/#updates).
2. Follow [server installation](https://www.relaydesk.johannes-bauer.dev/agents/v0.2.6/server.md) on the Docker host. Continue only after a healthy API and operator confirmation of the password change.
3. Review [configuration](https://www.relaydesk.johannes-bauer.dev/agents/v0.2.6/configuration.md). For a separate desktop, require a trusted HTTPS origin reachable there before registration.
4. Follow [desktop setup](https://www.relaydesk.johannes-bauer.dev/agents/v0.2.6/desktop.md) on the target machine. Verify the registration and agreed app access with the worker stopped.
5. Summarize server health, sign-in, connection verification, allowed apps and outstanding permissions. A verified connection does not prove a live workflow works. On failure, stop at the failed step and use [troubleshooting](https://www.relaydesk.johannes-bauer.dev/agents/v0.2.6/troubleshooting.md).
