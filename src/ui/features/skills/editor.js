import { form } from "../../components/modal.js";
import { nameInput, note } from "../../components/markup.js";
import { api } from "../../core/api.js";
import { listFilters } from "../../components/search.js";
import { $, dlg } from "../../components/dom.js";
import { done } from "../../commands.js";

function skillForm(skill) {
  form(
    skill ? "Edit skill" : "Create skill",
    nameInput("Skill name", "Search public documentation") +
      `<label>Description (optional)<input name="description" maxlength="1024" placeholder="What does this skill do and when should it run?"></label>` +
      `<label>Instructions<textarea name="instructions" maxlength="4000" required placeholder="Describe the permitted task and the expected result."></textarea></label>` +
      note("Computer Use sends instructions, input and screenshots to OpenAI. Use a dedicated session for low-risk tasks. Never include secrets."),
    skill ? "Save changes" : "Create skill",
    async (d) => {
      if (skill) await api("/skills/" + skill.id, d, "PUT");
      else {
        await api("/skills", d);
        listFilters.skills = 0;
        const search = $(".skills-list #flow-search");
        if (search) search.value = "";
      }
      done(skill ? "Skill updated" : "Skill created", "skills");
    },
  );
  if (skill) {
    dlg.querySelector("[name=name]").value = skill.name;
    dlg.querySelector("[name=description]").value = skill.description || "";
    dlg.querySelector("[name=instructions]").value = skill.instructions;
  }
}

export { skillForm };
