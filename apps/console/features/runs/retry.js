import { permitted } from "../../core/permissions.js";
import { find } from "../../core/selectors.js";

export function retryWorkflow(run) {
  if (
    run?.status !== "failed" || run.retry_id || !run.input ||
    !run.workflow_version || !permitted("run") || !permitted("content")
  ) return null;
  const workflow = find("workflows", run.workflow_id);
  return workflow?.enabled && workflow.version === run.workflow_version
    ? workflow
    : null;
}
