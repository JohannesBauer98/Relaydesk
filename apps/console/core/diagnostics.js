import { session } from "./state.js";

const records = [];
let epoch, sequence, caseId;

export function currentCase() {
  if (epoch !== session.epoch) {
    records.length = 0;
    sequence = 0;
    epoch = session.epoch;
    caseId = null;
  }
  if (!caseId) {
    const bytes = crypto.getRandomValues(new Uint8Array(6));
    caseId = "RD-" + Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("").toUpperCase();
  }
  return caseId;
}

export function record(code, status, id, duration) {
  currentCase();
  const entry = {
    schema: 1, source: "console", utc: new Date().toISOString(),
    seq: ++sequence, code, level: code === "REQUEST_OK" ? "INFO" : "ERROR",
  };
  if (Number.isInteger(status)) entry.status = status;
  if (Number.isFinite(duration)) entry.duration_ms = Math.round(duration);
  if (/^[a-f0-9]{32}$/.test(id)) entry.request_id = id;
  if (records.length === 200) records.shift();
  records.push(entry);
}

export function snapshot() {
  currentCase();
  return { entries: records.slice(), dropped: sequence - records.length };
}
