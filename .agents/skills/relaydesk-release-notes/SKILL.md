---
name: relaydesk-release-notes
description: Prepare or amend bilingual Relaydesk changelog entries when drafting release notes, cutting a release or updating VERSION.
---

# Relaydesk release notes

Read the release parity section of docs/development/checks.md. Confirm the target version, release date and previous tag from the release plan and Git history. If the date or version is undecided, draft the bullets separately until confirmed.

Compare the intended release against the previous tag. Group related commits by observable effect. Lead with changes operators or desktop users will notice. Describe affected platforms, changed defaults, permission implications and required actions where applicable. Verify migration, rollback and compatibility claims against the implementation and operations guide.

Use the documented Markdown format in CHANGELOG.md and translate each item into CHANGELOG.de.md in order. Preserve product labels, versions, link destinations and warnings. For a release bump, align VERSION, the README title and upgrade documentation. Keep release history out of the README.

Run `make sync-release` and `make test-parity`. Inspect the generated diff, including the previous release's links. For GitHub release copy, use the matching English section with repository links expanded to absolute URLs. Creating a tag, publishing or deploying requires separate authorization.
