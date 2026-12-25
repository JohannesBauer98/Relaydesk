
const pages = {
  workflows: ["Workflows", "workflow"],
  runs: ["Runs", "history"],
  approvals: ["Approvals", "inbox"],
  agents: ["Computers", "monitor"],
  members: ["Members", "users"],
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
  "Viewers see metadata only. Operators can run and cancel jobs. Reviewers can approve results. Workspace admins manage members and resources.";
const reviewHelp =
  "Approval applies to the returned result. It cannot stop or undo actions on the computer.";

export { pages, platforms, reviewHelp, roleHelp, roles };
