# Development checks

Use Python 3.9+ (3.12 recommended), Node 22+, npm, Google Chrome, Docker
and Compose. Run commands at repository root. `make doctor` checks Python,
Node and Docker. `make setup` creates .venv-dev and installs development
tools, the editable Python packages and Playwright Core. Chrome must already be installed. For image
fixture tests install the Pillow version in apps/agent/requirements/desktop.txt
into the same environment. No live desktop or API key is needed.

Application code lives under `apps/` and `packages/`. Keep imports such as `from agent`
and `from server` unchanged. The checkout launchers in `agent/` and
`host/` preserve `python -m agent` and `python -m host` without installation.
For direct imports outside Make, install with `python -m pip install -e .`
in your virtual environment. Install runtime dependencies separately for
the component you use. Update scripts that reference source files to use
the [repository map](../architecture/repository-map.md) and rebuild images and desktop bundles. To roll back, restore the
previous checkout, recreate the environment and rebuild. No database or
profile changes are needed.

| Command | Scope |
| --- | --- |
| make test-coverage | Combine Python unit and Compose integration coverage and require 100% of statements and branches in the application modules |
| make check | Host, desktop, scripts, console logic and syntax, and containerized server and contract tests |
| make test-scripts | Configuration, monitoring, webhook client, website links and source downloads using local fixtures |
| make test-agent / make test-host | Local Python suites with mocked OS and provider I/O |
| make test-server / make test-contracts | Full server suite or reviewed snapshots in a network-disabled container |
| make check-ui / make test-ui | Syntax or Chrome with intercepted sample responses |
| make fmt / make lint | Rewrite Python formatting or check for syntax and name errors |
| make typecheck | Incremental checks for providers, transport, permission rules and lease monitor |
| make test-architecture | Python dependency rules and ES module linking |
| make integration | Isolated Compose lifecycle, restart, connected providers and power checks |
| RELAYDESK_TEST_UI=1 make verify | Combined checks including Chrome and the loopback power scenario |

Image builds and setup can download dependencies. Tests use synthetic inputs.
For native platform checks see [native](../../apps/agent/native/README.md). Run those
separately on each platform. Inspect skipped tests and report coverage gaps.

For an intentional API change, edit the model, update all clients and the
[contract](../contract.md), run `make contracts` and inspect the generated
diff. Include a realistic synthetic example, compatibility notes and a
denied or interrupted case. The generator normalizes internal FastAPI names
for the two Poll models using their endpoint paths. Snapshot changes still
require review.

For console comparisons set RELAYDESK_REVIEW_IMAGE to a fresh PNG path
before running make test-ui on each revision. Never capture operator data.

## Release checks

`make security` scans the Git index, including staged changes, in disposable containers. It needs network access to resolve dependencies and query advisories. The Checks workflow runs it through `make lint` on pushes and pull requests. See [coverage and exceptions](../../SECURITY.md).

Set the numeric release version in `VERSION` before building. Python package metadata, macOS bundle marketing version, Windows application version and all four source downloads read it. Update the README and changelog, run the isolated installation and verify the tag matches the file before publishing.

The FastAPI upgrade adds optional `input` and `ctx` fields to its generic OpenAPI validation error schema. Relaydesk still returns a redacted 422 response through its custom handler. Worker schemas and payloads are unchanged.

### Release parity

After changing VERSION, update the README, upgrade instructions and changelog. Run `make sync-release` to rewrite the version labels and URLs in both languages and both legal pages. Run `make test-parity` to check the static links and agent status and setup text. Commit the reviewed result.

From a clean checkout of the intended release commit, run `python3 scripts/release/sync.py --build dist/release` with a fresh output directory. It creates a server ZIP from Git, four source ZIPs with the Docker packaging code and two checksum lists. Verify the seven files with `python3 scripts/release/sync.py --verify dist/release`. The release workflow checks candidate archives on PRs and downloads the published assets for comparison against the tag. Publish the static website only after the release check passes. The check itself never publishes anything.

## Reading coverage reports

Run `make test-coverage` with Docker Compose and access to PyPI. The target
installs coverage.py and Pillow in a temporary directory, instruments the
isolated app and migration processes, then runs the unit suite without
network access. The report includes `apps/agent/agent`, `apps/host/host`,
`apps/server/server` and `packages`. It excludes checkout launchers, native
frontends, tooling and tests. The threshold applies to this scope only.

`make test-ui` reports Chrome usage across the mocked console scenarios.
It counts UTF-16 source units covered at least once in first-party console
JavaScript and CSS, including unloaded files in the denominator. Nested V8
ranges distinguish skipped functions and blocks. CSS ranges indicate used
rules. These numbers depend on Chrome and do not measure assertions,
statement coverage, the public website or Node-only tests. Keep language
and platform measurements separate.
