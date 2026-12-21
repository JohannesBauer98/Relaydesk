# Repository map

Start at the smallest feature that owns the behavior. Trace consumers before
editing a request, permission, persistent record or public CLI flag.

| Task | Entry point | Closest test |
| --- | --- | --- |
| Add a workflow field | server/workflows/schemas.py, service.py and ui/features/workflows/editor.js | tests/integration/lifecycle.py and tests/e2e/smoke.cjs |
| Modify approved app paths | server/agents/validation.py and agent/workspace.py | tests/integration/connected.py and agent/test_workspace.py |
| Change trigger eligibility | server/triggers/routes.py, schedules.py and inbox.py | tests/unit/test_triggers.py and tests/integration/connected.py |
| Change admission or cancellation | server/runs/queueing.py and lifecycle.py | tests/integration/lifecycle.py |
| Change the worker protocol | server/workers/schemas.py, relaydesk_client/api.py, responses.py and agent/runtime/ | tests/contracts and agent/test_boundaries.py |
| Validate a computer action | server/integrations/openai/actions.py and agent/permissions/actions.py | contracts/examples/actions.json, tests/unit/test_model.py and agent/test_boundaries.py |
| Update model pricing | server/integrations/openai/pricing.py | tests/unit/test_model.py |
| Add a provider | host/providers/registry.py and an adapter next to it | host/test_providers.py and tests/integration/power.py |
| Change power scheduling | server/power/scheduler.py | tests/e2e/power.cjs |
| Edit a console page | ui/router.js, pages.js and features/ | tests/e2e and docs/ui-tests.md |
| Change worker startup | agent/cli/commands.py, agent/bridge.py and agent/runtime/options.py | agent/test_parity.py |
| Change console navigation or login | ui/core/state.js, ui/router.js and ui/sync.js | tests/e2e/recovery.cjs |
| Change a platform capability | agent/platforms/<os>/driver.py and native/<os>/ | agent/test_readiness.py and native/README.md |

The desktop CLI and native bridge share polling. The host broker shares
the outbound client and validates command batches before dispatch. The static server serves ui/ directly. Import new
console modules from an existing owner and keep style imports in cascade order.
