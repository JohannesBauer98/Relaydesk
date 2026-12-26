# Changelog

## [0.2.6](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.6) — 2026-12-26

- In a run waiting for [approval](docs/features/approvals.md#review-and-recover), select **Show screenshot** to compare the last available image before the pause with the preparation result and proposed steps. On narrow screens the steps appear below the image.
- Use **Enlarge** and **Actual size** to read small text, or **Hide** to remove the image from view. Each successful retrieval is audited. Zooming reuses the same image. The desktop stays reserved during review.

[Upgrade and rollback](docs/operations/operations.md#upgrade-to-v026) · From v0.2.5, resolve pending approvals before restarting the server and reload the console. No new database migration is needed. Update v0.2.5 agents if you require an exact version match.

## [0.2.5](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.5) — 2026-12-26

- Pause a workflow for [required approval](docs/features/approvals.md) and continue in the same window on the same computer. The updated agent keeps the desktop reserved during review. Leave the session unlocked and the window focused.
- Open **Approvals** to see assigned decisions, your own requests and completed results in separate lists. Review the proposed steps and the last screenshot when available. Assigned requesters can approve their own actions. Choose other reviewers if you need an independent check.
- Failed runs show the reason, recent steps and what to check before retrying. Use the [failure code](docs/integrations/openai.md#failure-codes) and request ID when available. Check the target app for partial changes before starting over.
- Select your username to change your password, manage two-factor authentication and review sessions. Local sign-in now asks for an authenticator or recovery code only after checking the password and only when a second factor is required.
- Organization admins can [pause and resume two-factor authentication](docs/features/identity.md#organization-wide-two-factor-authentication). During a pause, a password alone grants access to all local accounts, including admins. Resuming ends sessions that skipped an enrolled factor. SSO is unchanged.
- Explore the helpdesk example on the website, find downloads by platform and follow the new German and English guides for Docker, the console and desktop agents. Versioned setup instructions are also available for AI assistants.

[Upgrade and rollback](docs/operations/operations.md#upgrade-to-v025) · Resolve pending approvals and back up PostgreSQL, skill exports and configuration before migrations 016 and 017. Update the agents. **Convert old approval rules** under Required approval → Set up continuation. New runs using those rules are blocked until you save the revised workflow.

## [0.2.4](https://github.com/JohannesBauer98/Relaydesk/releases/tag/v0.2.4) — 2026-12-26

- Configure a separate OpenAI key and model for each workspace. The initial workspace keeps the existing settings. Other workspaces need their own key and model before they can run workflows.
- **Reconnect environment-only mailboxes** under Triggers in each workflow in the initial workspace. Microsoft 365 and IMAP connections now have separate credentials and cursors per workflow. Existing shared connections remain active. Check for missed messages during the switch.
- Retry a failed run after checking for partial changes. The new run starts from the beginning with fresh approvals and may incur additional API costs. Linux X11 now lists additional desktop apps and explains why some cannot be allowed.
- Compare [workflow versions](docs/features/workflow-versions.md) and restore a definition as a new, paused version. Current computer assignments and triggers stay in place. Set a limit of 1–200 model decisions per run. Updated agents stop after three identical cycles by default.
- Search all supported apps on macOS, Windows and Linux X11 and allow up to 64 per managed profile. The agent checks window changes after clicks and shortcuts. Review local grants before rolling back to an older agent.
- Configure single sign-on in the console, protect local accounts with an authenticator and revoke sessions. Sessions expire after 30 minutes of inactivity by default. [Identity controls](docs/features/identity.md) include access reviews, password recovery and directory deactivation.
- Rename workspaces without changing their links. The console now guides administrators through first-time setup and host registration. Members without admin access see run limits and computer availability instead of an incomplete workflow diagram.
- Set [deployment controls](docs/operations/controls.md) for queue length, parallel runs and per-decision reservations. Use [local diagnostic logs](docs/operations/diagnostics.md) to trace requests and runs independently of the audit history.
- Update custom build paths for the new repository layout. Operators can require signatures for prebuilt agent packages. Source ZIPs remain available as a fallback. The optional macOS release mount serves Apple Silicon builds only.

[Upgrade and rollback](docs/operations/operations.md#upgrade-to-v024) · Back up PostgreSQL, skill exports and the original storage key before applying migrations 008–015. Update the server and agents together.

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
