import { tag } from "./markup.js";

const statusColors = {
  approved: "green",
  succeeded: "green",
  failed: "red",
  rejected: "red",
  cancelled: "",
  uncertain: "gold",
  pending: "gold",
  queued: "",
  running: "blue",
};
const statusName = (s) =>
  ({ pending: "Pending approval", uncertain: "Check outcome" })[s] ??
  s.charAt(0).toUpperCase() + s.slice(1);
const statusTag = (s) => tag(statusName(s), statusColors[s]);

export { statusColors, statusName, statusTag };
