import { admin, canRun } from "../../core/permissions.js";
import { btn, esc, note } from "../../components/markup.js";
import { session } from "../../core/state.js";
import { form, modal } from "../../components/modal.js";
import { online, poolSummary, readyCount } from "../../core/computers.js";
import { find } from "../../core/selectors.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { dlg } from "../../components/dom.js";

const launch = (f) =>
  canRun() && f.enabled ? btn("launch:" + f.id, "Run", "play", "primary") : "";
function poolReport(f) {
  const machines = f.agent_ids.map(k => find("agents", k)).filter(Boolean);
  const computers = machines.map(a => a.name + " (" + online(a, f) + ")").join(", ");
  return `<h3>${esc(f.name)}</h3><small>${poolSummary(machines, f)}</small><p>${esc(computers)}</p>
 ${readyCount(machines, f) ? "" : note("No computer is ready. This job will wait in the queue.")}`;
}

export function refreshRunPool() {
  const panel = dlg.querySelector("#run-pool");
  if (!panel) return;
  const workflow = find("workflows", Number(panel.dataset.id));
  const html = workflow ? poolReport(workflow) : note("Workflow no longer available.");
  if (panel.innerHTML !== html) panel.innerHTML = html;
}

function launchForm(f) {
  if (!session.state.openai_configured) {
    return modal(
      "OpenAI key required",
      admin()
        ? note("Add an API key and choose a model for this workspace before starting a run.")
        : note("Ask a workspace administrator to add an API key in Settings → OpenAI."),
      admin() ? btn("openai", "Configure OpenAI", "settings-2", "primary") : "",
    );
  }
  const caution = "This job can perform actions in a live session. OpenAI will receive screenshots and input. Do not provide secrets.";
  form(
    "Run workflow",
    `<div id="run-pool" data-id="${f.id}">${poolReport(f)}</div>
 <label>Input<textarea name="input" required maxlength="2000"></textarea></label>` +
      note(caution + " Members with content access can see the input and result."),
    "Start run",
    async (d) => {
      let run;
      try {
        run = await api(`/workflows/${f.id}/run`, d);
        if (!Number.isSafeInteger(run?.id) || run.id < 1)
          throw new TypeError("Missing run ID.");
      } catch (e) {
        if (e.name === "TimeoutError" || e.name === "TypeError")
          throw new Error(
            "No response received. Check Runs before retrying to avoid duplicate jobs.",
          );
        throw e;
      }
      done(`Run #${run.id} submitted`, "runs/" + run.id);
    },
  );
  dlg.querySelector("textarea").focus();
}

export { launch, launchForm };
