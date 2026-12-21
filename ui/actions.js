import { closeModal, form, modal } from "./components/modal.js";
import { eventView, loadEvents, paintEvents } from "./features/audit/events.js";
import { $, dlg } from "./components/dom.js";
import { sync } from "./sync.js";
import { api } from "./core/api.js";
import { signIn } from "./features/auth/session.js";
import { copySecret, secret } from "./components/secret.js";
import { passwordForm, userForm } from "./features/users/forms.js";
import { find, nameOf } from "./core/selectors.js";
import { admin } from "./core/permissions.js";
import { openaiForm } from "./features/settings/openai.js";
import { skillForm } from "./features/skills/editor.js";
import { esc, note, textBlock } from "./components/markup.js";
import { done } from "./commands.js";
import { changeHost, hostForm, hostSetup } from "./features/computers/hosts.js";
import { powerForm } from "./features/computers/power.js";
import { agentForm, deleteComputer, modeGuide } from "./features/computers/settings.js";
import { agentDetail, desktopApps } from "./features/computers/applications.js";
import { pairing } from "./features/computers/pairing.js";
import { listFilters } from "./components/search.js";
import { session } from "./core/state.js";
import { render } from "./router.js";
import { flowForm } from "./features/workflows/editor.js";
import { triggerSummary } from "./features/workflows/triggers.js";
import { emailForm, removeTrigger, scheduleForm, updateHook } from "./features/workflows/forms.js";
import { launchForm } from "./features/workflows/launch.js";
import { lookupForm } from "./features/runs/lookup.js";
import { reviewHelp } from "./core/navigation.js";

function action(a, k) {
  switch (a) {
    case "close":
      return closeModal();
    case "onlyAI":
      if (eventView.run) {
        eventView.ai = !eventView.ai;
        paintEvents();
        return;
      }
      const prefix = $("#filters").elements.namedItem("action");
      prefix.value = prefix.value === "openai." ? "" : "openai.";
      return $("#filters").requestSubmit();
    case "clearEvents":
      $("#filters").reset();
      $("#filters").elements.q.focus();
      $("#filters").elements.until.setCustomValidity("");
      return $("#filters").requestSubmit();
    case "older":
      eventView.params.set("before", eventView.rows.at(-1).id);
      return loadEvents(eventView);
    case "newest":
      eventView.params.delete("before");
      return loadEvents(eventView);
    case "refresh":
      return sync(true);
    case "logout":
      return api("/logout", {}).then(() => {
        location.hash = "";
        signIn();
      });
    case "copy":
      return copySecret();
    case "user":
      return userForm();
    case "edit":
      return userForm(find("users", k));
    case "openai":
      if (admin()) return openaiForm();
      return;
    case "password":
      return passwordForm();
    case "skill":
      return skillForm();
    case "editSkill":
      return skillForm(find("skills", k));
    case "deleteSkill": {
      const s = find("skills", k);
      return form(
        "Delete skill",
        note(
          `Delete “${s.name}” and its SKILL.md file? This cannot be undone.`,
        ),
        "Delete skill",
        async () => {
          await api("/skills/" + k, {}, "DELETE");
          done("Skill deleted", "skills");
        },
      );
    }
    case "viewSkill": {
      const s = find("skills", k);
      return modal(
        s.name,
        `<p>${esc(s.description || "")}</p>${textBlock(s.instructions)}`,
      );
    }
    case "host":
      return hostForm();
    case "hostSetup":
      return hostSetup();
    case "viewHost":
    case "editHost":
      return hostForm(find("hosts", k), a === "viewHost");
    case "deleteHost": {
      const h = find("hosts", k);
      form("Delete host", note(`Delete “${h.name}” and revoke its token? This cannot be undone.`),
        "Delete host", async () => {
          await api("/hosts/" + k, {}, "DELETE");
          done("Host deleted");
        });
      dlg.querySelector('[type="submit"]').className = "delete-confirm";
      return;
    }
    case "enableHost":
    case "rotateHost":
      return changeHost(find("hosts", k), a === "rotateHost");
    case "power":
      return powerForm(find("agents", k));
    case "unlink":
      return form("Unlink target", note("Stop managing power for " + nameOf("agents", k) + "? The worker stays registered."), "Unlink target", async () => {
        await api(`/agents/${k}/power`, {host_id: null});
        done("Target unlinked");
      });
    case "agent":
      return agentForm();
    case "mode":
      return modeGuide(find("agents", k));
    case "editComputer":
      return agentForm(find("agents", k));
    case "deleteComputer":
      return deleteComputer(find("agents", k));
    case "desktopApps":
      return desktopApps(find("agents", k));
    case "viewComputer":
      return agentDetail(find("agents", k));
    case "rotate": {
      const agent = find("agents", k);
      return form(
        "Rotate token",
        note(
          "The existing token for " +
            agent.name +
            " will stop working. This may interrupt an active run.",
        ),
        "Rotate token",
        async () => {
          const r = await api(`/agents/${k}/rotate`, {});
          secret("Token rotated", "New agent token", r.token, pairing(agent));
        },
      );
    }
    case "switch": {
      const agent = find("agents", k);
      const title = agent.enabled ? "Disable computer" : "Enable computer";
      return form(
        title,
        note(
          agent.name +
            (agent.enabled
              ? " will lose access. Check any active runs for partial changes."
              : " can connect and claim jobs again."),
        ),
        title,
        async () => {
          await api(`/agents/${k}`, { enabled: !agent.enabled }, "PATCH");
          done("Computer updated");
        },
      );
    }
    case "filter":
      listFilters[session.page] = k;
      return render();
    case "manageApps":
      flowForm(find("workflows", k));
      return dlg.querySelector("[name=access]").focus();
    case "editFlow":
      return flowForm(find("workflows", k));
    case "deleteFlow": {
      const f = find("workflows", k);
      form(
        "Delete “" + f.name + "”?",
        note(
          "This permanently removes the workflow and all its triggers. Past runs and audit records stay available.",
        ) + textBlock(triggerSummary(f)),
        "Delete workflow",
        async () => {
          await api("/workflows/" + k, {}, "DELETE");
          done("Workflow deleted", "workflows");
        },
      );
      dlg.querySelector('[type="submit"]').className = "delete-confirm";
      return;
    }
    case "flow":
      return flowForm();
    case "schedule":
      return scheduleForm(find("workflows", k));
    case "email":
      return emailForm(find("workflows", k));
    case "removeschedule":
    case "removeemail":
      return removeTrigger(find("workflows", k), a.slice(6));
    case "hookon":
    case "hookoff":
    case "rotatehook":
      return updateHook(find("workflows", k), a);
    case "toggle": {
      const f = find("workflows", k);
      const title = f.enabled ? "Pause workflow" : "Resume workflow";
      return form(
        title,
        note(
          f.name +
            (f.enabled
              ? " will stop accepting new submissions and cancel queued jobs. Running jobs can still finish."
              : " will accept new submissions."),
        ),
        title,
        async () => {
          await api(`/workflows/${k}`, { enabled: !f.enabled }, "PATCH");
          done("Workflow updated");
        },
      );
    }
    case "panel":
      session.step = k;
      render();
      if (innerWidth < 676) $(".panel").scrollIntoView();
      return;
    case "launch":
      return launchForm(find("workflows", k));
    case "lookup":
      return lookupForm();
    case "approve":
    case "reject":
    case "cancel": {
      const cancel = a === "cancel";
      const title = cancel
        ? "Cancel run"
        : a === "approve"
          ? "Approve result"
          : "Reject result";
      return form(
        title,
        `<p>Run #${k}</p>` +
          note(
            cancel
              ? "The worker may have already performed some steps. Verify any partial changes on the target system."
              : reviewHelp,
          ),
        title,
        async () => {
          await api(
            `/runs/${k}/` + (cancel ? "cancel" : "review"),
            cancel ? {} : { approve: a === "approve" },
          );
          done(cancel ? "Cancellation requested" : "Decision recorded");
        },
      );
    }
  }
}

export { action };
