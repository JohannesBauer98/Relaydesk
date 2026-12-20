# Console smoke test

This optional test uses an isolated, temporary Chrome profile. It intercepts all page requests, serves the static console from disk and returns mock API responses. No Docker stack, OpenAI key or running worker is needed. It does not test server authorization, machine interaction or live webhooks.

Run from the repository root with Node.js 22+, npm and Google Chrome installed. The first command downloads Playwright Core into a local test directory.

```sh
npm install --prefix .relaydesk/ui-tests --ignore-scripts --no-save playwright-core@1.51.1
NODE_PATH="$PWD/.relaydesk/ui-tests/node_modules" node tests/ui-smoke.cjs
```

Alternatively, provide an existing installation with `PLAYWRIGHT_CORE` set to the absolute path of the playwright-core package directory. The test exits nonzero on failure.

The test covers sign-in, registration, one-time tokens, both skill forms, workflow creation, search, filters, editing, confirmed deletion, simultaneous triggers, mailbox selection, webhook enablement, manual submission, approving a result, rendering untrusted text, mobile page width, creating users and role-specific controls.
