import { check, note, password, select, username } from "../../components/markup.js";
import { roles } from "../../core/navigation.js";
import { form } from "../../components/modal.js";
import { api } from "../../core/api.js";
import { done } from "../../commands.js";

function userForm(user) {
  const body =
    (user
      ? note(user.username)
      : username +
        "<small>Use 3–64 letters, numbers, dots, underscores or hyphens.</small>" +
        password("Initial password (12–128 characters)", "password", true)) +
    select("role", "Account role", roles, user?.role ?? "viewer") +
    (user ? check("enabled", "Account enabled", user.enabled) : check("default_access","Also grant this role in the initial workspace")) +
    note("Admin grants organization control. Changing the account role also updates an existing direct role in the initial workspace. Manage other grants under Members.");
  form(
    user ? "Edit user" : "Add user",
    body,
    user ? "Save changes" : "Create user",
    async (d) => {
      if (user)
        await api(
          `/users/${user.id}`,
          { role: d.role, enabled: !!d.enabled },
          "PATCH",
        );
      else await api("/users", {...d, default_access: !!d.default_access});
      done(user ? "User updated" : "User created", "users");
    },
  );
}

function passwordForm() {
  form(
    "Change password",
    password("Current password", "current") +
      password("New password (12–128 characters)", "password", true),
    "Change password",
    async (d) => {
      await api("/password", d);
      done("Password changed");
    },
  );
}

export { passwordForm, userForm };
