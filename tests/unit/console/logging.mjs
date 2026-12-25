import assert from "node:assert/strict";
import { record } from "../../../apps/console/core/diagnostics.js";

const messages = [];
const warn = console.warn;
try {
  console.warn = (...args) => messages.push(args);
  record("AUTH_DENIED", 401, "a".repeat(32), 12.4);
  record("NETWORK_ERROR", "private", "private", "private");
  record("private");
} finally {
  console.warn = warn;
}
assert.equal(messages.length, 2);
assert.equal(messages[0][0], "Relaydesk");
const entry = JSON.parse(messages[0][1]);
assert.equal(entry.request_id, "a".repeat(32));
assert.equal(entry.duration_ms, 12);
assert.equal(entry.status, 401);
assert.doesNotMatch(JSON.stringify(messages), /private/);
