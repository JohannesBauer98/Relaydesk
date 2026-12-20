# Relaydesk contributor guide

Relaydesk is a self-hosted control plane for audited, trigger-driven desktop work. One deployment serves one organization. Use English for project files, UI, and docs.

## Where to work
- `server/` implements the Python API, PostgreSQL queue, authorization, audit and OpenAI integration. Keep API credentials in the control plane.
- `agent/` is the outbound-only worker. Keep machine permissions narrow. Never implement an arbitrary shell, arbitrary scripts, or model-selected remote code execution.
- `ui/` is the same-origin web console. Render user and model data as text. Avoid remote assets and browser storage of secrets.
- `docs/` records the API contract, operating model and validation notes. Treat README.md as the operator entry point.
- `tests/` and `scripts/` contain local checks. Run `make check` for offline checks and `make integration` for the isolated Compose test. Keep test resources separate from operator data.

## Workflow
1. Inspect git status and relevant tests first. Keep unrelated user changes. Avoid editing generated or vendored files.
2. Update the contract and both callers when changing a wire format. Keep schema upgrades repeatable, and document migration and rollback.
3. Exercise success, permission failures and interruption paths. No live desktop or billable checks in CI. Describe skipped checks and their impact.
4. Never commit credentials, local environments, browser profiles, screenshots of user data, or run logs. Do not publish, push, or run a real workflow without user authorization.
5. For releases verify the documented fresh-install path. Distinguish tested platforms from unverified ports. Never claim enterprise certification.
6. Include clearly labeled before-and-after screenshots in the description of every pull request that changes the UI so reviewers can verify the changes directly in the PR. Use sample data and keep sensitive information out of screenshots.
