import { session, view } from "../core/state.js";
import { permitted } from "../core/permissions.js";
import { api } from "../core/api.js";
import { currentCase, snapshot } from "../core/diagnostics.js";
import { archive } from "../core/zip.js";
import { modal } from "../components/modal.js";
import { esc, textBlock } from "../components/markup.js";
import { dlg } from "../components/dom.js";

const outcomes = new Set(["STARTED", "FAILED", "CANCELLED", "SKIPPED", "UNCERTAIN",
  "SUCCEEDED", "REJECTED", "PENDING", "QUEUED", "APPROVED", "REQUESTED"]);

function project(row) {
  if (!outcomes.has(row?.code) || !Number.isFinite(Date.parse(row.utc))) return [];
  const event = { schema: 1, source: "app", utc: new Date(row.utc).toISOString(),
    code: row.code, level: ["FAILED", "UNCERTAIN"].includes(row.code) ? "WARN" : "INFO" };
  if (typeof row.request_id === "string" && /^[a-f0-9]{32}$/.test(row.request_id))
    event.request_id = row.request_id;
  return [event];
}

export async function diagnostics() {
  const epoch = session.epoch, route = location.href, id = currentCase();
  const { entries, dropped } = snapshot();
  let remote = [], omitted = 0;
  if (session.me && view.page === "runs" && view.id && permitted("audit")) {
    try {
      const result = await api("/runs/" + view.id + "/diagnostics");
      remote = result.events.slice(0, 200).flatMap(project);
      if (Number.isSafeInteger(result.omitted)) omitted = result.omitted;
    } catch { /* Offline export remains available. */ }
  }
  if (session.epoch !== epoch || location.href !== route || dlg.open) return;
  const rows = [...entries, ...remote].sort((a, b) => a.utc.localeCompare(b.utc));
  const now = Date.now();
  const anchor = Date.parse(rows.filter(r => r.level !== "INFO").at(-1)?.utc) || now;
  const since = new Date(anchor - 600000).toISOString();
  const until = new Date(Math.min(now, anchor + 300000)).toISOString();
  const selected = rows.filter(r => r.utc >= since && r.utc <= until);
  const sources = ["console"];
  const missing = ["agent", "host", "Docker"];
  if (selected.some(r => r.source === "app")) sources.push("app");
  else missing.push("app");
  const first = selected.find(r => r.level !== "INFO");
  const version = session.state?.server_version;
  const last = selected.filter(r => r.level === "INFO" && (!first || r.utc <= first.utc)).at(-1);
  const files = {
    "summary.txt": [id, "First issue: " + (first?.code || "None recorded"),
      "Last successful phase: " + (last?.code || "unknown"),
      "Inspect the target before repeating an interrupted action."].join("\n"),
    "timeline.jsonl": selected.map(r => JSON.stringify(r)).join("\n") + "\n",
    "environment.json": JSON.stringify({ version: /^\d+\.\d+\.\d+$/.test(version) ? version : "unknown" }, null, 2),
    "manifest.json": JSON.stringify({ schema: 1, case: id, sources, missing, since, until,
      counts: { dropped, omitted, outside_window: rows.length - selected.length } }, null, 2),
  };
  const blob = archive(files);
  modal("Diagnostics", `<p>Review this private report before sharing. Nothing is sent automatically.</p>
    <div class="between"><strong>${id}</strong><button id="copy-case" type="button">Copy case ID</button></div>
    <p>${sources.join(", ")} · ${selected.length} event${selected.length === 1 ? "" : "s"} · ${blob.size} bytes</p>
    <small>${since} – ${until}<br>Not included: ${missing.join(", ")}</small>
    <hr>${Object.entries(files).map(([name, text]) =>
      `<details><summary>${esc(name)}</summary>${textBlock(text)}</details>`).join("")}`,
    '<button id="save-report" type="button" class="primary">Save diagnostics ZIP</button>');
  dlg.querySelector("#copy-case").onclick = async e => {
    try { await navigator.clipboard.writeText(id); e.target.textContent = "Copied"; }
    catch { e.target.textContent = "Select the ID to copy"; }
  };
  dlg.querySelector("#save-report").onclick = () => {
    if (session.epoch !== epoch) return;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "Relaydesk-" + until.replace(/[-:.]/g, "") + "-" + id + ".zip";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  };
}
