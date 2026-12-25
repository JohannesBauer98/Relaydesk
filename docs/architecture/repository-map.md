# Repository map

The five applications live in `apps/`. Each Python process has an importable
package under its application directory. The root `agent/` and `host/`
directories are launchers for uninstalled checkouts. Only the two outbound
processes use `packages/relaydesk_client/`.

The server serves `apps/console/`. Deploy the independent public site from
`apps/website/`. Update external hosting settings that still point to
`src/website/`. Compose uses `infrastructure/docker/Dockerfile` with the
repository root as its build context. Keep operator commands in `scripts/`,
archive builders in `scripts/build/`, checks in `scripts/checks/` and
version synchronization in `scripts/release/`.

Start at the smallest feature that owns the behavior. Trace consumers before
editing a request, permission, persistent record or public CLI flag.

| Task | Entry point | Closest test |
| --- | --- | --- |
| Change workspace membership | apps/server/server/workspaces/ (routes, schemas and service) | tests/integration/connected.py |
| Add a workflow field | apps/server/server/workflows/schemas.py, service.py and apps/console/features/workflows/editor.js | tests/integration/lifecycle.py and tests/e2e/smoke.cjs |
| Modify approved app paths | apps/server/server/agents/validation.py and apps/agent/agent/workspace.py | tests/integration/connected.py and tests/unit/agent/test_workspace.py |
| Change trigger eligibility | apps/server/server/triggers/routes.py, schedules.py and inbox.py | tests/unit/server/test_triggers.py and tests/integration/connected.py |
| Change admission or cancellation | apps/server/server/runs/queueing.py and lifecycle.py | tests/integration/lifecycle.py |
| Change the worker protocol | apps/server/server/workers/schemas.py, packages/relaydesk_client/api.py, responses.py and apps/agent/agent/runtime/ | tests/contracts and tests/unit/agent/test_boundaries.py |
| Validate a computer action | apps/server/server/integrations/openai/actions.py and apps/agent/agent/permissions/actions.py | contracts/examples/actions.json, tests/unit/server/test_model.py and tests/unit/agent/test_boundaries.py |
| Update model pricing | apps/server/server/integrations/openai/pricing.py | tests/unit/server/test_model.py |
| Add a provider | apps/host/host/providers/registry.py and an adapter next to it | tests/unit/host/test_providers.py and tests/integration/power.py |
| Change power scheduling | apps/server/server/power/scheduler.py | tests/e2e/power.cjs |
| Edit a console page | apps/console/router.js, pages.js and features/ | tests/e2e and docs/development/ui-tests.md |
| Change worker startup | apps/agent/agent/cli/commands.py, apps/agent/agent/bridge.py and apps/agent/agent/runtime/options.py | tests/unit/agent/test_parity.py |
| Change console navigation or login | apps/console/core/state.js, apps/console/router.js and apps/console/sync.js | tests/e2e/recovery.cjs |
| Change a platform capability | apps/agent/agent/platforms/<os>/driver.py and apps/agent/native/<os>/ | tests/unit/agent/test_readiness.py and apps/agent/native/README.md |

The desktop CLI and native bridge share polling. The host broker shares
the outbound client and validates command batches before dispatch. The static server serves apps/console/ directly. Import new
console modules from an existing owner and keep style imports in cascade order.
