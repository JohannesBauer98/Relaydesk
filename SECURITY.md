# Security policy

## Report privately

[Report a vulnerability on GitHub](https://github.com/JohannesBauer98/Relaydesk/security/advisories/new). Sign in and include the affected tag or commit, operating system, deployment mode, expected behavior, observed impact and a minimal reproduction with synthetic data. Keep details out of public issues and pull requests. Never attach credentials, production screenshots, database dumps or raw logs.

If a credential was exposed, revoke it at its issuer and review the audit history. Removing a file or commit alone cannot revoke a credential.

## Support and deployment

Security fixes target the current beta on `main`. Older tags have no separate maintenance branch. Use a private deployment with HTTPS, a dedicated low-privilege desktop and sample data. Review [validation limits](docs/development/validation.md), [approval semantics](docs/features/approvals.md) and [operations](docs/operations/operations.md) before enabling real work.

## Dependency checks

The [Checks workflow](.github/workflows/checks.yml) scans the tracked snapshot with Gitleaks and audits resolved Python dependencies on Linux with Python 3.12. This excludes OS-specific and legacy interpreter pins. Use Python 3.12 for desktop installations. Dependabot checks for package updates weekly.

The audit excludes [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) because Relaydesk does not use Pillow's ImageMath operations. The check fails if Python sources reference that module. Reassess on every Pillow update and remove the exception when a patched version is available.
