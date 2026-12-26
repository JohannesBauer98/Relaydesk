# Console smoke test

This optional test uses an isolated, temporary Chrome profile. It intercepts all page requests, serves the static console from disk and returns mock API responses. No Docker stack, OpenAI key or running worker is needed. It does not test server authorization, machine interaction or live webhooks.

Run from the repository root with Node.js 22+, npm and Google Chrome installed. The first command downloads Playwright Core into a local test directory.

```sh
npm install --prefix .relaydesk/ui-tests --ignore-scripts --no-save playwright-core@1.51.1
NODE_PATH="$PWD/.relaydesk/ui-tests/node_modules" node tests/smoke/console.cjs
```

Alternatively, provide an existing installation with `PLAYWRIGHT_CORE` set to the absolute path of the playwright-core package directory. The test exits nonzero on failure.

The test covers sign-in, registration, one-time tokens, workflow creation, legacy instructions, step insertion, drag and keyboard-accessible reordering, undo, bulk text editing, save conflicts, search, filters, editing, confirmed deletion, simultaneous triggers, mailbox selection, webhook enablement, manual submission, run history pagination, sorting, filters, retry after a failed history request, approving a result, rendering untrusted text, mobile page width, creating users and role-specific controls.

## Host agent with the isolated server

With the Chrome and Playwright Core prerequisites above, run:

```sh
NODE_PATH="$PWD/.relaydesk/ui-tests/node_modules" RELAYDESK_TEST_UI=1 make integration
```

This opt-in path uses Chrome and a real host broker against the disposable Compose deployment. It registers a host, loads the console's Wake-on-LAN example, replaces the destination with loopback, links a worker, queues a job and checks locked and ready transitions through completion. UDP traffic stays on 127.0.0.1. The guest worker responses are simulated. No cloud account, LAN host, real desktop session or OpenAI key is required.

## Desktop mode review

The Chrome test uses fixture workers and hosts. It checks the mode guide, unsaved edits, the action menu, linked computers, providers and the edit footer at 320 and 1360 pixels. The optional Compose test waits for the updated host link count before deleting the test host.

| Sample screen | Before | After |
| --- | --- | --- |
| Computers | [Overview](../assets/images/desktop-modes/overview-before.png) | [Overview](../assets/images/desktop-modes/overview-after.png) |
| Worker settings | [Edit](../assets/images/desktop-modes/edit-before.png) | [Edit](../assets/images/desktop-modes/edit-after.png) and [mode guide](../assets/images/desktop-modes/mode-after.png) |
| Host settings | [Edit](../assets/images/desktop-modes/host-before.png) | [Edit](../assets/images/desktop-modes/host-after.png) |
| macOS | [Settings](../assets/images/desktop-modes/mac-before.png) | [Settings](../assets/images/desktop-modes/mac-after.png) |
| Linux X11 | [Settings](../assets/images/desktop-modes/linux-before.png) | [Settings](../assets/images/desktop-modes/linux-after.png) |

These native screenshots use test profiles. Windows protocol tests and a cross-build do not exercise WPF rendering. Use the [Windows sample command](../../apps/agent/native/windows/README.md) to verify it on Windows.

## Module and review checks

Run `make check-ui test-architecture` to validate syntax and local module
imports. The Chrome runner loads shared fixtures from tests/e2e/console.cjs.
The recovery scenarios in tests/e2e/recovery.cjs cover audit navigation,
unreadable submission replies, missing or invalid run IDs and a late 401
after signing back in.
Run `RELAYDESK_REVIEW_IMAGE=/tmp/relaydesk-review.png make test-ui` with
a fresh output path to capture the synthetic history page. Use separate
paths for each revision and verify both images before posting.

## Workflow email triggers

Compare the [design](../assets/images/email-trigger/screens.svg) with the synthetic workflow at 1290 × 815 pixels [before](../assets/images/email-trigger/before.png) and [after](../assets/images/email-trigger/after.png). The [workflow settings](../assets/images/email-trigger/settings.png) and [email rule dialog](../assets/images/email-trigger/rule.png) show an example invoice workflow. The mobile smoke test adds, edits and removes an IMAP connection without a preconfigured inbox.

## Failed runs

Compare the same synthetic six-step run at 1360 × 900 pixels
[before](../assets/images/run-failures/before.png) and
[after](../assets/images/run-failures/after.png). Set `RELAYDESK_FAILURE_IMAGE`
and `RELAYDESK_FAILURE_DETAILS_IMAGE` to fresh PNG paths when running
`make test-ui` to capture the summary and [expanded details](../assets/images/run-failures/details.png).
`tests/e2e/runFailure.cjs` also covers missing receipts, older events,
late responses, unavailable history, restricted access and narrow screens.

## Approval screenshots

Compare the same synthetic invoice run [before](../review/approval-preview/before.jpg)
and [after revealing the screenshot](../review/approval-preview/after.jpg).
The images use the same test data, clock and viewport. `tests/e2e/approvalPreview.cjs`
covers keyboard controls, mobile layout, denied and missing images, late responses,
escalation and expiry. `tests/e2e/approvalCompose.cjs` checks the preview audit
count with a synthetic worker and PostgreSQL.
