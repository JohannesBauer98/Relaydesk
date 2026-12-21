import { form, modal } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { find } from "../../core/selectors.js";
import { skillForm } from "./editor.js";
import { esc, note, textBlock } from "../../components/markup.js";
import { done } from "../../commands.js";

export const skillsActions = {
  skill() {
    return skillForm();
  },
  editSkill(k) {
    return skillForm(find("skills", k));
  },
  deleteSkill(k) {
    const s = find("skills", k);
    return form(
      "Delete skill",
      note(`Delete “${s.name}” and its SKILL.md file? This cannot be undone.`),
      "Delete skill",
      async () => {
        await api("/skills/" + k, {}, "DELETE");
        done("Skill deleted", "skills");
      },
    );
  },
  viewSkill(k) {
    const s = find("skills", k);
    return modal(
      s.name,
      `<p>${esc(s.description || "")}</p>${textBlock(s.instructions)}`,
    );
  },
};
