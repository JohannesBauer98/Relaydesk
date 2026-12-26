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

## How a computer-use run works

```mermaid
sequenceDiagram
    participant R as Relaydesk
    participant A as Agent
    participant T as Target app
    participant M as OpenAI
    A->>R: Poll for work
    R-->>A: Job, input and temporary lease
    loop Until a result, stop or timeout
        A->>T: Capture the configured window or desktop
        A->>R: Send screenshot and feedback
        R->>M: Request the next decision
        M-->>R: Proposed actions or final answer
        R-->>A: Return validated decision
        opt Action requested and locally permitted
            A->>T: Perform the action
        end
    end
    A->>R: Report result or error
    R->>R: Record outcome and optional review
```

**When does approval happen?** [Required approval](../features/approvals.md) pauses the run after preparation, reserving the current desktop and lease for the following steps. **Completion review** records acceptance or rejection of the final result after execution. Neither can undo clicks. Use a read-only account for preparation and enforce consequential decisions in the target application.

## Find a change

- [Repository map](repository-map.md) pairs features with test entry points.
- [Boundaries](dependency-rules.md) explains allowed imports and ownership.
- [Request and run lifecycle](run-lifecycle.md) follows transactions, claims and failures.
- [Data and trust boundaries](data-model.md) covers ownership and recovery.
- [Decisions](../decisions/README.md) records why the boundaries exist.
- [Development](../development/checks.md) lists commands, fixtures and coverage limits.

The [operator contract](../contract.md) covers semantics outside generated
request models. Keep deployment instructions in the root README.
