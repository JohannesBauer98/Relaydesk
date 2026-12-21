# Repository map

Start at the smallest feature that owns the behavior. Trace consumers before
editing a request, permission, persistent record or public CLI flag.

| Task | Entry point | Closest test |
| --- | --- | --- |
| Add a workflow field | src/server/workflows/schemas.py, service.py and src/ui/features/workflows/editor.js | tests/integration/lifecycle.py and tests/e2e/smoke.cjs |
| Modify approved app paths | src/server/agents/validation.py and src/agent/workspace.py | tests/integration/connected.py and tests/unit/agent/test_workspace.py |
| Change trigger eligibility | src/server/triggers/routes.py, schedules.py and inbox.py | tests/unit/server/test_triggers.py and tests/integration/connected.py |
| Change admission or cancellation | src/server/runs/queueing.py and lifecycle.py | tests/integration/lifecycle.py |
| Change the worker protocol | src/server/workers/schemas.py, src/relaydesk_client/api.py, responses.py and src/agent/runtime/ | tests/contracts and tests/unit/agent/test_boundaries.py |
| Validate a computer action | src/server/integrations/openai/actions.py and src/agent/permissions/actions.py | contracts/examples/actions.json, tests/unit/server/test_model.py and tests/unit/agent/test_boundaries.py |
| Update model pricing | src/server/integrations/openai/pricing.py | tests/unit/server/test_model.py |
| Add a provider | src/host/providers/registry.py and an adapter next to it | tests/unit/host/test_providers.py and tests/integration/power.py |
| Change power scheduling | src/server/power/scheduler.py | tests/e2e/power.cjs |
| Edit a console page | src/ui/router.js, pages.js and features/ | tests/e2e and docs/ui-tests.md |
| Change worker startup | src/agent/cli/commands.py, src/agent/bridge.py and src/agent/runtime/options.py | tests/unit/agent/test_parity.py |
| Change console navigation or login | src/ui/core/state.js, src/ui/router.js and src/ui/sync.js | tests/e2e/recovery.cjs |
| Change a platform capability | src/agent/platforms/<os>/driver.py and src/native/<os>/ | tests/unit/agent/test_readiness.py and src/native/README.md |

The desktop CLI and native bridge share polling. The host broker shares
the outbound client and validates command batches before dispatch. The static server serves src/ui/ directly. Import new
console modules from an existing owner and keep style imports in cascade order.
