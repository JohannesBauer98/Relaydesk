# Validation and support

The pilot was exercised on an Apple Silicon Mac with Docker Desktop, PostgreSQL 17 and a local Chrome worker. The results below distinguish live runs from tests using fixtures.

| Path | Evidence |
| --- | --- |
| Fresh install and app restart | Isolated Compose test with generated passwords and empty database, followed by persistence checks. |
| Access and audit | Tested sign-in, role checks, disabled sessions, password change, secret exclusion, audit paging and restricted database role. |
| Work distribution | Twelve concurrent deliveries of one signed event yielded one run. Ten concurrent claim requests across two simulated devices assigned two distinct jobs. Tested wrong lease, cancellation, revocation, expired lease, pause and result review. |
| macOS Chrome and live OpenAI | Manual read-only example returned visible page content. A signed webhook caused the browser to search the Python documentation for asyncio and return the first result. An earlier repeated-screen loop was stopped. The adapter now matches the preceding computer call to the current screenshot and stops repeated screenshot-only requests. |
| Google | Real Google traffic encountered a human verification page. The unattended attempt returned no results. A fixture verifies extraction of visible headings in Chrome. Google can require manual intervention. |
| Console | Chrome checks on the live stack verified login, navigation, workflow and result views. A separate mocked smoke test verifies the creation dialogs and role-specific controls. |
| Native desktop | macOS dependencies loaded. This test environment lacked Accessibility access. Local discovery listed installed macOS apps without launching them. A network-isolated Xvfb/Openbox fixture automatically detected and launched Mousepad and Galculator, exercised pointer and keyboard calls and switched back to the original editor window. macOS and Windows native control, Wayland and live model-driven desktop switching remain unverified. |

Run these from the repository root. Tests do not require a paid model or a connection to a business application. Docker and package installation may require downloads.

```sh
make check
make integration
# Optional, with browser worker dependencies and Chrome installed
RELAYDESK_TEST_CHROME=1 .venv-agent/bin/python -m unittest discover -s agent -p 'test_*.py'
```

The isolated integration suite creates a temporary Compose project, binds a random loopback port and tears down its own volume. It does not import server credentials from .env. See [console test instructions](ui-tests.md) and [model tests](openai.md).

Before handling sensitive data, separately validate application-specific success criteria, recovery after ambiguous writes, access revocation during a live run, backup recovery, network policy and sustained load on each supported operating system.

## SSO, email and timer coverage

The server suite verifies discovery and signed ID token fixtures, PKCE, role assignments, unexpected issuers, nonce mismatch, wrong tenants, wrong audience, single-use state, local/SSO account separation and disabled accounts. It uses a test issuer and synthetic credentials. Verify the actual assignment and Conditional Access policy with an authorized Entra test user before rollout.

The inbox tests include a temporary TLS IMAP server on loopback, Graph HTTP fixtures, immutable IDs, parallel polling, matching and nonmatching metadata, cursor recovery, deduplication and fixed-input automation. No external tenant or production mailbox is used. Provision a separate test mailbox before live acceptance testing. The Compose integration test exercises the actual PostgreSQL-backed scheduler, pause and resume, overdue slots and workflow routing. Calendar tests cover both Berlin daylight saving transitions.

## Power management

- `make check` exercises host configuration restrictions, receipt retention, adapter commands and failure handling, plus worker readiness checks using local doubles.
- `make integration` uses real PostgreSQL, HTTP, migrations, permissions and queue leases. It covers capacity limits, concurrent polls, warm workers, token separation and rotation, timeout, cancellation, ownership, idle suspend and the provider examples in [the operator guide](providers.md). CLI tools, sockets and remote provider endpoints are simulated in the matrix.
- The [optional Chrome integration](ui-tests.md#host-agent-with-the-isolated-server) includes a real broker process and a loopback packet. Browser smoke tests separately exercise the management dialogs and role restrictions.

Real hypervisor versions, physical wake behavior, cloud permissions and billing, unattended desktop recovery, operating system locks and fleet throughput require separate qualification. Test one disposable machine per provider under supervision. Verify initial state, start, worker readiness, one successful job, idle behavior, a locked guest, lost connectivity and the resulting audit events. Inspect provider state and costs after every test.
