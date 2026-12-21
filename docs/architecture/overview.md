# Relaydesk architecture

The browser talks to FastAPI on the same origin. The control plane owns the
PostgreSQL queue, audit history, tenant credentials and OpenAI calls. Only the
migration job uses the schema owner. Desktop workers and host brokers initiate
outbound requests. A broker operates locally configured targets. It cannot
choose desktop actions. The desktop worker checks permissions independently
before applying any model action.

Start with the feature and its tests. For cross-process changes update the
producer, consumers, contract examples and upgrade notes together. Run
`make test-contracts` to compare against the reviewed snapshots. Regenerate
with `make contracts` only for intentional changes and inspect the diff.

## Find a change

- [Repository map](repository-map.md) pairs features with test entry points.
- [Boundaries](dependency-rules.md) explains allowed imports and ownership.
- [Request and run lifecycle](run-lifecycle.md) follows transactions, claims and failures.
- [Data and trust boundaries](data-model.md) covers ownership and recovery.
- [Decisions](../decisions/README.md) records why the boundaries exist.
- [Development](../development/checks.md) lists commands, fixtures and coverage limits.

The [operator contract](../contract.md) covers semantics outside generated
request models. Keep deployment instructions in the root README.
