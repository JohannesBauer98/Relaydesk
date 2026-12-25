import { tag } from "./markup.js";

const statusColors = {
  approved: "green",
  succeeded: "green",
  failed: "red",
  rejected: "red",
  cancelled: "",
  uncertain: "gold",
  pending: "gold",
  awaiting_approval: "gold",
  approval_expired: "red",
  action_rejected: "red",
  queued: "",
  running: "blue",
};
const statusName = (s) =>
  ({
    awaiting_approval: "Awaiting approval",
    approval_expired: "Approval expired",
    action_rejected: "Action rejected",
    pending: "Pending approval",
    uncertain: "Check outcome",
  })[s] ?? s.charAt(0).toUpperCase() + s.slice(1);
const statusTag = (s) => tag(statusName(s), statusColors[s]);

export { statusColors, statusName, statusTag };
