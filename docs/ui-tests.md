# Console smoke test

This optional test uses an isolated, temporary Chrome profile. It intercepts all page requests, serves the static console from disk and returns mock API responses. No Docker stack, OpenAI key or running worker is needed. It does not test server authorization, machine interaction or live webhooks.

Run from the repository root with Node.js 22+, npm and Google Chrome installed. The first command downloads Playwright Core into a local test directory.

```sh
npm install --prefix .relaydesk/ui-tests --ignore-scripts --no-save playwright-core@1.51.1
NODE_PATH="$PWD/.relaydesk/ui-tests/node_modules" node tests/ui-smoke.cjs
```

Alternatively, provide an existing installation with `PLAYWRIGHT_CORE` set to the absolute path of the playwright-core package directory. The test exits nonzero on failure.

The test covers sign-in, registration, one-time tokens, both skill forms, workflow creation, search, filters, editing, confirmed deletion, simultaneous triggers, mailbox selection, webhook enablement, manual submission, approving a result, rendering untrusted text, mobile page width, creating users and role-specific controls.

## Host agent with the isolated server

With the Chrome and Playwright Core prerequisites above, run:

```sh
NODE_PATH="$PWD/.relaydesk/ui-tests/node_modules" RELAYDESK_TEST_UI=1 make integration
```

This opt-in path uses Chrome and a real host broker against the disposable Compose deployment. It registers a host, loads the console's Wake-on-LAN example, replaces the destination with loopback, links a worker, queues a job and checks locked and ready transitions through completion. UDP traffic stays on 127.0.0.1. The guest worker responses are simulated. No cloud account, LAN host, real desktop session or OpenAI key is required.
