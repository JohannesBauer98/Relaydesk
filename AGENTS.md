# Relaydesk contributor guide

Relaydesk is a self-hosted control plane for audited, trigger-driven desktop work. One deployment serves one organization. Use English for project files, UI, and docs.

## Where to work
- `apps/server/server/` implements the Python API, PostgreSQL queue, authorization, audit and OpenAI integration. Keep API credentials in the control plane.
- `apps/agent/agent/` is the outbound-only worker. Keep machine permissions narrow. Never implement an arbitrary shell, arbitrary scripts, or model-selected remote code execution.
- `apps/console/` is the same-origin web console. Render user and model data as text. Avoid remote assets and browser storage of secrets.
- `docs/` records the API contract, operating model and validation notes. Treat README.md as the operator entry point.
- `tests/` and `scripts/` contain local checks. Run `make check` for offline checks and `make integration` for the isolated Compose test. Keep test resources separate from operator data.

## Workflow
1. Inspect git status and relevant tests first. Keep unrelated user changes. Avoid editing generated or vendored files.
2. Update the contract and both callers when changing a wire format. Keep schema upgrades repeatable, and document migration and rollback.
3. Exercise success, permission failures and interruption paths. No live desktop or billable checks in CI. Describe skipped checks and their impact.
4. Never commit credentials, local environments, browser profiles, screenshots of user data, or run logs. Do not publish, push, or run a real workflow without user authorization.
5. For releases verify the documented fresh-install path. Distinguish tested platforms from unverified ports. Never claim enterprise certification.
6. Include clearly labeled before-and-after screenshots in the description of every pull request that changes the UI so reviewers can verify the changes directly in the PR. Use sample data and keep sensitive information out of screenshots.

## Local releases

Use [relaydesk-local-release](.agents/skills/relaydesk-local-release/SKILL.md) for every Relaydesk release, including resuming a release after its PR merges. Prepare English and German notes before tagging. For an authorized stable release, verify the published downloads locally and then publish the matching website through Sites. Keep preparation-only tasks, drafts and prereleases unpublished on the stable site. Never delegate publication to GitHub Actions.

## Logging and audit

- For each new operation, review the success, denial, interruption and rollback paths. Record sensitive reads, permission changes and business transitions in PostgreSQL with the verified actor, workspace, target and outcome. Keep mutations and their audit records in the same transaction. Commit export access before streaming data.
- Keep technical logs independent of audit storage. Use the fixed fields in `packages/relaydesk_diagnostics/` and correlate requests and runs by ID. Report successful transitions only after commit. Avoid logging every successful poll.
- Never put credentials, session cookies, request bodies, screenshots or raw exception messages in logs or audit details. Test redaction and failure handling with synthetic data. Update [the logging guide](docs/operations/diagnostics.md) and [audit history](docs/operations/operations.md#audit-history) when coverage or retention changes.

## Agent interface parity

- Keep the CLI (`python -m agent`) and the native Windows, macOS and Linux interfaces supported together. Preserve existing CLI automation, exit codes, token-file and environment authentication, and operation without GUI packages.
- Implement shared agent capabilities once in `apps/agent/agent/`. Expose changes to user-facing agent behavior through all four interfaces in the same PR. Keep permission boundaries, verification, managed polling, cancellation, retries and failure handling consistent.
- Update the [parity matrix](apps/agent/README.md#interface-parity), shared contract tests and affected native tests with every capability change. Document unavoidable OS or interaction differences and their verification status. Never weaken a safety restriction to match another interface.
- Before merging, check all four interfaces. Include CLI examples, platform test results and outstanding gaps in the PR. Treat an unexplained difference as a regression.

## Navigating changes

Read the [architecture overview](docs/architecture/overview.md), the
[repository map](docs/architecture/repository-map.md) and the nearest
component guide. Keep changes scoped to the owning feature and its consumers.
Use `make doctor` for prerequisites, `make setup` for optional development
tools and `make test-contracts` to check API compatibility. Never accept
snapshot churn without explaining the wire change.
