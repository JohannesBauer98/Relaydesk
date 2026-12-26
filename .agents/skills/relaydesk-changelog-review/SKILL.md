---
name: relaydesk-changelog-review
description: Audit Relaydesk release notes, German translations and generated website changelogs for consistency before release or after a layout change.
---

# Review the Relaydesk changelog

Run `make test-parity` before regenerating anything so stale output remains visible. Compare the latest CHANGELOG.md section with the changes since the preceding tag and the upgrade instructions. Check the German translation for omitted conditions, negations, platform limits, version numbers and recovery steps. The automated comparison checks structure and link targets only.

When reviewing the website, serve apps/website as the site root. Follow the version badge from each home page. Check /changelog/ and /en/changelog/ at desktop and mobile widths, including the language switch, current badge, an older permalink, upgrade links and GitHub destinations. Verify that long notes wrap without horizontal scrolling and that historic tags still point to their own releases.

Report discrepancies with version, path and impact. If asked to fix them, edit the Markdown sources or shared renderer and CSS, run `make sync-release`, then repeat parity and run `make test-scripts`. Include before and after screenshots for UI pull requests.
