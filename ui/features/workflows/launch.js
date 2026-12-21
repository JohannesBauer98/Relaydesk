import { canRun } from "../../core/permissions.js";
import { btn, esc, note } from "../../components/markup.js";
import { session } from "../../core/state.js";
import { form, modal } from "../../components/modal.js";
import { nameOf } from "../../core/selectors.js";
import { joined } from "../../components/list.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";
import { dlg } from "../../components/dom.js";

const launch = (f) =>
  canRun() && f.enabled ? btn("launch:" + f.id, "Run", "play", "primary") : "";
function launchForm(f) {
  if (!session.state.openai_configured) {
    return modal(
      "OpenAI key required",
      note(
        "Ask an administrator to add an API key in Settings → OpenAI.",
      ),
    );
  }
  const computers = f.agent_ids.map((k) => nameOf("agents", k)).join(", ");
  const caution = "This job can perform actions in a live session. OpenAI will receive screenshots and input. Do not provide secrets.";
  form(
    "Run workflow",
    `<h3>${esc(f.name)}</h3><small>${esc(joined([nameOf("skills", f.skill_id), computers]))}</small>
 <label>Input<textarea name="input" required maxlength="2000"></textarea></label>` +
      note(caution + " All workspace users can see the input and result."),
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
