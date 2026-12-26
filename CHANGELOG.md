# Changelog

## [0.2.3](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.3) — 2026-12-25

- Resolve competing macOS windows using Accessibility focus and Quartz geometry. Keep pointer checks in place when suggestions cover the target.
- Wait for a stable new window after a new-window shortcut. Keep existing and foreign windows protected and report the last observed condition on timeout.
- Allow a brief focus transition before capturing the same managed window again. No additional input or permissions are required.

[Upgrade and rollback](docs/operations/operations.md#upgrade-to-v023)

## [0.2.2](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.2) — 2026-12-25

- Update FastAPI to 0.162.5, Uvicorn to 0.54.0, HTTPX to 0.29.0 and Psycopg to 3.3.10.
- Preserve the full audit route template for failed requests on shared and workspace routes. Check agent request schemas through FastAPI route contexts.
- Keep the 0.2.1 database schema and agent protocol.

[Upgrade and rollback](docs/operations/operations.md#upgrade-to-v022)

## [0.2.1](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.1) — 2026-12-25

- Check compatibility before saving a registration. Review server and agent versions in Settings and see ready and online counts separately across workflow views.
- Open Downloads from System overview without registering a computer. Busy computers, blocked desktops and incompatible app restrictions no longer count as ready. Jobs can still queue.
- Show desktop readiness and agent compatibility in Computers. Explicitly blocked desktops wait for recovery, including those without power management.
- Guide desktop and CLI setup together. Rebuild agents to report their version and add matching metadata to prebuilt downloads.
- Synchronize the German and English website with VERSION and verify all five source archives and both checksum files.

[Upgrade and rollback](docs/operations/operations.md#upgrade-to-v021)

## [0.2.0](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.0) — Public Beta · 2026-12-24

- Configure workspaces, roles and group mappings. Review access and decisions in the audit history.
- Run Computer Use workflows through the CLI or native test builds. Select approved applications locally or explicitly grant full desktop access.
- Write and reorder Computer Use steps without losing workflow triggers. Edit or retire computer registrations, follow actions and OpenAI requests in run history and export audit events.
- Add a [required decision](docs/features/approvals.md) before a separate desktop task or simulation. Completion review remains available after execution.
- Preserve the preparation proposal separately when dispatching approved work. A model failure no longer shows the proposal as the final result. Both phases share the 30-decision limit.
- Manage the model and key in Settings and review estimated costs. Configure multiple mailboxes and optional host power management.
- Update FastAPI, Starlette and Pillow. Use Python 3.12 for agents and review [dependency coverage](SECURITY.md).

**Upgrade from 0.1.0** — Browser workers and the built-in Google search skill are retired. Migration pauses affected search workflows and cancels their queued jobs. Review existing Computer Use assignments before connecting a desktop worker. Back up PostgreSQL, drain work and review [migration and rollback](docs/operations/operations.md#upgrade-from-v010-to-v020) and [approval recovery](docs/features/approvals.md#upgrade-and-rollback) before upgrading. Rebuild agents and reapprove apps locally.

## [0.1.0](https://github.com/JohannesBauer98/Relaydesk/tree/v0.1.0) — 2026-12-20

- Initial tagged release.
