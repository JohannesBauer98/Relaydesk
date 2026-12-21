
const pages = {
  workflows: ["Workflows", "workflow"],
  runs: ["Runs", "history"],
  approvals: ["Approvals", "inbox"],
  agents: ["Computers", "monitor"],
  skills: ["Skills", "blocks"],
  users: ["Users", "users"],
  audit: ["Audit log", "scroll-text"],
  settings: ["Settings", "settings-2"],
};
const roles = [
  ["operator", "Operator"],
  ["viewer", "Viewer"],
  ["admin", "Admin"],
];
const platforms = { macos: "macOS", windows: "Windows", linux: "Linux" };
const roleHelp =
  "Viewers can see workflows, inputs and results. Operators can also run and cancel jobs. Admins can manage users, change configuration and review results.";
const reviewHelp =
  "Approval applies to the returned result. It cannot stop or undo actions on the computer.";

export { pages, platforms, reviewHelp, roleHelp, roles };
