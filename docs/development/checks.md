# Development checks

Use Python 3.12, Node 22+, npm, Google Chrome, Docker
and Compose. Run commands at repository root. `make doctor` checks Python,
Node and Docker. `make setup` creates .venv-dev and installs development
tools, the editable Python packages and Playwright Core. Chrome must already be installed. For image
fixture tests install the Pillow version in apps/agent/requirements/desktop.txt
into the same environment. No live desktop or API key is needed.

Application code lives under `apps/` and `packages/`. Keep imports such as `from agent`
and `from server` unchanged. The checkout launchers in `agent.py` and
`host.py` preserve `python -m agent` and `python -m host` without installation.
For direct imports outside Make, install with `python -m pip install -e .`
in your virtual environment. Install runtime dependencies separately for
the component you use. Update scripts that reference source files to use
the [repository map](../architecture/repository-map.md) and rebuild images and desktop bundles. To roll back, restore the
previous checkout, recreate the environment and rebuild. No database or
profile changes are needed.

| Command | Scope |
| --- | --- |
| make test-coverage | Combine Python unit and Compose integration coverage and require 100% of statements and branches in the Python modules and operator scripts |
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

On macOS, run `.venv-agent/bin/python -m tests.smoke.macos_windows` locally
with the desktop dependencies installed to verify window ID lookup. The check
switches focus between two transparent windows in its own process. It sends
no input, captures no images and leaves other applications in the foreground.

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

Set the numeric release version in `VERSION` before building. Python package metadata, macOS bundle marketing version, Windows application version and all four agent source downloads read it. Update the README and changelog, run the isolated installation and verify the tag matches the file before publishing.

The FastAPI upgrade adds optional `input` and `ctx` fields to its generic OpenAPI validation error schema. Relaydesk still returns a redacted 422 response through its custom handler. Worker schemas and payloads are unchanged.

### Signed desktop applications

For a release with prebuilt applications, follow the [local signing workflow](signed-releases.md). Run `make release-native` on each platform, then `make release-sign` and `make release-verify` on the signing host. The signed release includes the seven source assets.

### Release parity

Start a stable release in local Codex with [relaydesk-local-release](../../.agents/skills/relaydesk-local-release/SKILL.md). For example, ask Codex to “Publish Relaydesk X.Y.Z locally and update the website.” A preparation-only request stops before tagging or publication. The skill runs in the local session. Releases created independently on GitHub do not start a local session.

The skill writes paired notes from the changes since the previous tag and passes JSON on stdin. The following example illustrates the format. Replace the version, date, changes and optional upgrade paragraph with actual release information.

```sh
make release-prepare <<'JSON'
{
  "version": "0.2.4",
  "date": "2026-12-27",
  "changes": [
    {"en": "Show release history in both languages.", "de": "Der Versionsverlauf ist in beiden Sprachen verfügbar."}
  ],
  "upgrade": {
    "en": "[Upgrade and rollback](docs/operations/operations.md#upgrade-to-v024)",
    "de": "[Upgrade und Rollback](docs/operations/operations.md#upgrade-to-v024)"
  }
}
JSON
```

Preparation validates a temporary copy before updating VERSION, current README references, both changelogs and the generated pages. Repeating the same version stops without adding duplicate entries. Review the diff and commit the reviewed files before tagging.

For manual corrections, update VERSION, the README title and upgrade instructions. Keep the README link to [the changelog](../../CHANGELOG.md). Use the repository skills [relaydesk-release-notes](../../.agents/skills/relaydesk-release-notes/SKILL.md) to draft the entry and [relaydesk-changelog-review](../../.agents/skills/relaydesk-changelog-review/SKILL.md) to check it.

Prepend a section to CHANGELOG.md using the release version and date. Follow this pattern, replacing the placeholders and linking to the relevant upgrade section when applicable.

```markdown
## [X.Y.Z](https://github.com/JohannesBauer98/Relaydesk/releases/tag/vX.Y.Z) — YYYY-MM-DD

- Describe the change and its effect on users.

[Upgrade and rollback](docs/operations/operations.md#upgrade-to-vXYZ)
```

Translate the body in [CHANGELOG.de.md](../../CHANGELOG.de.md) under `## X.Y.Z`. Keep one line per bullet, then optional paragraphs separated by blank lines. Use plain text, bold and repository-relative Markdown links. Match the order and link targets of each item. The English heading supplies the date, release URL and optional beta label for both languages.

Edit the public setup guides in [German](../website/de.html) and [English](../website/en.html). Use XML-compatible HTML and keep chapter IDs, platform tabs, definition terms and command keys aligned. The generator in [guides.py](../../scripts/release/guides.py) copies named command examples from the operator and agent guides. Update the original fenced block when a command changes. Keep the matching first line unique.

Edit the desktop examples, computer pool comparison and editor tour in both home pages. Keep the old demo routes as redirects to `#workflow`. Edit the package list in `docs/website/downloads.de.html` and `downloads.en.html`. Keep the version, package and language placeholders intact. These pages share the home page header and footer with the guides and changelog. Keep the legal pages’ navigation in sync.

Run `make sync-release` to update the home and legal pages and regenerate both translations of the downloads, changelog and setup guides. Review and include the generated pages. Run `make test-parity` to check version order, translation structure, generated pages, download links and agent setup guidance. Check translation accuracy separately.

From a clean checkout of the intended release commit, run `python3 scripts/release/sync.py --build dist/release` with a fresh output directory. It creates a server ZIP from Git, four source ZIPs with the Docker packaging code and two checksum lists. Verify the seven files with `python3 scripts/release/sync.py --verify dist/release`. The release workflow checks candidate archives on PRs and downloads the published assets for comparison against the tag. Publish the static website only after the release check passes. The check itself never publishes anything.

### Publish the website locally

After the stable GitHub release is public, the same skill runs `make release-site-check` in the clean tagged checkout. The command needs Git and an authenticated GitHub CLI. It checks the latest stable release and its commit, downloads the seven expected assets into a temporary directory and verifies their contents locally. It never writes to GitHub or Sites. Existing GitHub Actions remain independent validation checks.

On success the skill uses the connected Sites plugin to deploy only the verified commit’s `apps/website/` tree to the existing public Relaydesk project. Verify [German](https://www.relaydesk.johannes-bauer.dev/changelog/) and [English](https://www.relaydesk.johannes-bauer.dev/en/changelog/) against the new version. If interrupted, ask local Codex to resume website publication for that version. Reuse an existing saved version when possible. Restore the previous working Sites version if the live update fails verification.

## Reading coverage reports

Run `make test-coverage` with Docker Compose and access to PyPI. The target
installs coverage.py and Pillow in a temporary directory, instruments the
isolated app and migration processes, then runs the unit suite without
network access. The 100% threshold includes the Python agent, host,
server, shared packages, checkout launchers, Linux login module and
Python scripts. Test files are outside the denominator. Set
`COVERAGE_JSON=/absolute/path/report.json` to retain per-file and branch
results. The extensionless GTK launcher requires a separate Linux run.

The native CI jobs print file-level results. On Linux, run the GTK tests
under Xvfb and D-Bus with the system Python and coverage.py as shown in
`.github/workflows/native.yml`. On macOS, use
`RELAYDESK_COVERAGE=1 apps/agent/native/macos/check.sh` to profile the Swift
fixtures with LLVM. Check the line and region columns separately. The
fixture intercepts activation, the application event loop and login
services. It constructs offscreen controls and invokes the actions passed
to SwiftUI. The tests use a private directory for the launch lock.

On Windows the protocol project also links the WPF window, uses an
in-memory registry and builds a temporary worker from its own test binary.
Run the Windows job commands in a clean test output directory. Coverlet
measures the application files linked into the fixture executable, including
the screenshot startup path, elevated launch refusal and single-instance
signaling. The test assembly supplies a synthetic identity, isolates named
objects and intercepts window presentation and shutdown requests. The
production WPF build runs separately.
The cross-platform .NET target still tests the protocol without WPF.

`make test-ui` reports per-file Chrome usage across mocked console
scenarios and local website fixtures. The collector saves coverage before
full reloads and unions nested V8 ranges across scenarios. It measures
UTF-16 source units, including unloaded first-party files in the console
denominator. CSS ranges show used rules. Import directives, comments and
whitespace may be outside all rule ranges. The responsive controls test
also checks the import list against the styles directory and verifies that
each child stylesheet exposes parsed rules. The website stylesheet is
reported separately. No third-party scripts are counted.

`make check-ui` tests website redirects and the module checker in Node.
To collect their V8 profiles, set `NODE_V8_COVERAGE` to an empty temporary
directory when running `node tests/unit/console/modules.cjs`. Each child
writes a profile. Merge hits by source path and offset, including nested
zero-count ranges, before computing a percentage.

Do not average statement, branch, LLVM line, Chrome range and file
execution percentages. They describe different units. An exercised line
does not guarantee that its effects were asserted.
