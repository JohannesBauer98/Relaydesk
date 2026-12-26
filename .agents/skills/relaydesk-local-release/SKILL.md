---
name: relaydesk-local-release
description: Run the local Relaydesk release process in Codex for a new stable version, prepare bilingual release notes or resume publication of its verified website. Use for German and English release requests.
---

# Local Relaydesk release

Run locally from the Relaydesk repository. A request to publish a stable Relaydesk release includes updating the existing public website after verification unless the user opts out. For preparation, review, test builds or drafts, stop before public changes. Never start a release from a push, an unrelated PR merge or a website edit.

## Prepare before tagging

1. Read the release parity section of docs/development/checks.md. Check the target version, date, current stable tag, worktree and intended release commit. For an immediate release use today’s local date. For an already published version resume at **Verify and publish**. For an already prepared version check the existing entries instead of inserting duplicates.
2. Use $relaydesk-release-notes to derive paired English and German changes from the actual diff and operator guidance. Supply the documented JSON to `make release-prepare` on stdin yourself. Check the upgrade section and both languages with $relaydesk-changelog-review. Correct any problems in the sources, run `make sync-release` and recheck parity.
3. Run the repository release checks and fresh-install verification. Include VERSION, README, both changelogs, upgrade docs and generated pages in the reviewed release commit before tagging. Continue through the authorized release process. If waiting for a release PR, include the remaining steps and intended version in the handoff so the merge task resumes this skill.

## Publish the release

1. Check for an existing draft, published release and tag first. Never move a published tag, replace assets silently or create a duplicate release. If a tag exists, confirm that it points to the reviewed commit.
2. From the clean final commit, build and verify the seven files per docs/development/checks.md. Use the English changelog entry with absolute links for GitHub release notes. If the release tag is missing, create it at the reviewed commit and push it only within the authorized release.
3. For a new release, use `gh release create <tag> --verify-tag --draft --notes-file <notes> <verified-files>`. Verify the draft assets before publishing with `gh release edit <tag> --draft=false`. A draft or prerelease must not update the stable site. Continue immediately with website publication for an authorized stable release.

## Verify and publish

1. From the clean checkout of the published tag, run `make release-site-check`. Require success. This uses the GitHub CLI locally, verifies the latest stable tag and checks the five downloaded ZIPs and both checksum lists. Keep the printed commit SHA.
2. Use $sites to open the existing public Relaydesk project. Match the active custom domain www.relaydesk.johannes-bauer.dev and preserve identity, audience, domains and hosting settings. Record the current live version for rollback. Never create a replacement project.
3. Export `git archive <verified-sha>:apps/website` into an empty temporary directory. Compare it with the Site's configured static directory. Reconcile unexpected hosted changes before overwriting. Copy only this verified tree into the static directory. Keep .openai/hosting.json untouched. If the matching version is already live, verify it and skip deployment. If only saved, resume that version.
4. Use the Sites source helper for the static checkout, save and deploy the verified version. Confirm terminal success. Check both home pages, /changelog/ and /en/changelog/ on the public domain for the intended version, language switch and release links. Report the GitHub release and both live links.
5. On failure report which step failed and the last verified version. Resume from the existing release or saved Site version after fixing the cause. If the public update is broken, restore the previous working Site version and verify both languages. Keep any unrelated newer publication intact.
