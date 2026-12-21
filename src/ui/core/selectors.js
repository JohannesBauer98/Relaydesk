import { session } from "./state.js";

// Index cross-references once per response, independent of pool size.
const indexes = new WeakMap();
function find(list, key) {
  const column = list === "power" ? "agent_id" : "id";
  const rows = session.state[list];
  if (!indexes.has(rows))
    indexes.set(rows, new Map(rows.map((row) => [row[column], row])));
  return indexes.get(rows).get(key);
}
const nameOf = (list, key) => find(list, key)?.name ?? `#${key}`;
const retired = (s) => s.kind != null && s.kind !== "computer";
const fmt = (s) =>
  s
    ? new Date(s).toLocaleString("en-GB", {
        dateStyle: "medium",
        timeStyle: "medium",
      })
    : "—";
const pendingRuns = () =>
  session.state.pending ?? session.state.runs.filter((r) => r.status === "pending");

export { find, fmt, nameOf, pendingRuns, retired };
