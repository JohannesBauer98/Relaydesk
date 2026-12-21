import { closeModal, form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { session } from "../../core/state.js";
import { render } from "../../router.js";

function lookupForm() {
  form(
    "Find a run",
    `<label>Run ID<input name="key" type="number" min="1" required></label>`,
    "Open run",
    async (d) => {
      const r = await api(`/runs/${Number(d.key)}`);
      session.outsideRun = r;
      closeModal();
      location.hash = "runs/" + r.id;
      render();
    },
  );
}

export { lookupForm };
