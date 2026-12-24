# Contributing

Check the author address with `git var GIT_AUTHOR_IDENT` before committing. For privacy, use your GitHub-provided noreply address with `git config --local user.email "YOUR_NOREPLY_ADDRESS"`.

Start with AGENTS.md. Use a short-lived branch and open a pull request describing the operator-visible change, security implications, migration impact, and exact checks run. Include a regression test for behavior changes. For security reports use the [private reporting instructions](SECURITY.md). Do not include production data or secrets in issues.

Use the [repository map](docs/architecture/repository-map.md) to find owners
and tests. See [development checks](docs/development/checks.md) for local
setup and [architecture decisions](docs/decisions/README.md) for constraints.
