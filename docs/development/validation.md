# Validation and support

The pilot was exercised on an Apple Silicon Mac with Docker Desktop, and PostgreSQL 17. The results below distinguish live runs from tests using fixtures.

| Path | Evidence |
| --- | --- |
| Fresh install and app restart | Isolated Compose test with generated passwords and empty database, followed by persistence checks. |
| Access and audit | Tested sign-in, role checks, disabled sessions, password change, secret exclusion, audit paging and restricted database role. |
| Work distribution | Twelve concurrent deliveries of one signed event yielded one run. Ten concurrent claim requests across two simulated devices assigned two distinct jobs. Tested wrong lease, cancellation, revocation, expired lease, pause and result review. |
| Console | Chrome checks on the live stack verified login, navigation, workflow and result views. A separate mocked smoke test verifies the creation dialogs and role-specific controls. |
| Native desktop | Local discovery listed installed macOS apps without launching them. Two test windows with identical bounds returned distinct focused IDs on macOS. A network-isolated Xvfb/Openbox fixture discovered Mousepad and used an explicit local path for Galculator. It checked window capture, keyboard focus, Control-F and Control-Z input and switching back to the original editor window. The fixture simulated session availability because the container has no logind. Before shortcut handling was generalized, the direct desktop agent completed a live Safari workflow on macOS, including opening a new window, navigating, reading a result and verifying closure. An earlier foreground application change stopped keyboard input. Windows protocol tests and the WPF cross-build passed in a .NET container. Linux GTK checks passed under Xvfb. Live direct desktop model control on Windows and Linux remains unverified. Shared offline tests cover application-independent shortcuts, bounded focus recovery, partial input and closure verification. Live model-driven tests of the generalized shortcuts are pending. Wayland is unsupported. |

Run these from the repository root. Tests do not require a paid model or a connection to a business application. Docker and package installation may require downloads.

```sh
make check
make integration
```

The isolated integration suite creates a temporary Compose project, binds a random loopback port and tears down its own volume. It does not import server credentials from .env. See [console test instructions](ui-tests.md) and [model tests](../integrations/openai.md).

Before handling sensitive data, separately validate application-specific success criteria, recovery after ambiguous writes, access revocation during a live run, backup recovery, network policy and sustained load on each supported operating system.

## SSO, email and timer coverage

The server suite verifies discovery and signed ID token fixtures, PKCE, role assignments, unexpected issuers, nonce mismatch, wrong tenants, wrong audience, single-use state, local/SSO account separation and disabled accounts. It uses a test issuer and synthetic credentials. Verify the actual assignment and Conditional Access policy with an authorized Entra test user before rollout.

The inbox tests include a temporary TLS IMAP server on loopback, Graph HTTP fixtures, immutable IDs, parallel polling, matching and nonmatching metadata, cursor recovery, deduplication and fixed-input automation. No external tenant or production mailbox is used. Provision a separate test mailbox before live acceptance testing. The Compose integration test exercises the actual PostgreSQL-backed scheduler, pause and resume, overdue slots and workflow routing. Calendar tests cover both Berlin daylight saving transitions.

## Power management

- `make check` exercises host configuration restrictions, receipt retention, adapter commands and failure handling, plus worker readiness checks using local doubles.
- `make integration` uses real PostgreSQL, HTTP, migrations, permissions and queue leases. It covers capacity limits, concurrent polls, warm workers, token separation and rotation, timeout, cancellation, ownership, idle suspend and the provider examples shown in the console’s host setup guide (loaded with Node.js 22+). CLI tools, sockets and remote provider endpoints are simulated in the matrix.
- The [optional Chrome integration](ui-tests.md#host-agent-with-the-isolated-server) includes a real broker process and a loopback packet. Browser smoke tests separately exercise the management dialogs and role restrictions.

Real hypervisor versions, physical wake behavior, cloud permissions and billing, unattended desktop recovery, operating system locks and fleet throughput require separate qualification. Test one disposable machine per provider under supervision. Verify initial state, start, worker readiness, one successful job, idle behavior, a locked guest, lost connectivity and the resulting audit events. Inspect provider state and costs after every test.
