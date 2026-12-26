import { api } from "../../core/api.js";
import { find, fmt } from "../../core/selectors.js";
import { session } from "../../core/state.js";
import { orgAdmin } from "../../core/permissions.js";
import { form, modal, closeModal, toast } from "../../components/modal.js";
import { btn, esc, note, password, row, tag, textBlock } from "../../components/markup.js";
import { secret } from "../../components/secret.js";
import { done } from "../../commands.js";
import { signIn } from "../auth/session.js";

const code = '<label>Authenticator or recovery code<input type="password" name="code" required autocomplete="one-time-code" maxlength="80"></label>';

function organizationFactor() {
  const policy = session.state.mfa_policy;
  if (!orgAdmin() || !policy) return;
  const pause = policy.enabled;
  const confirm = session.me.sso ? "" : password("Current password") +
    (pause && session.state.mfa_enrolled ? code : "");
  form(
    pause ? "Pause 2FA for the organization?" : "Enable optional 2FA?",
    note(pause
      ? "All local accounts, including administrators, will sign in with just a password. Pending setups will be cancelled. Saved authenticators and recovery codes will be kept."
      : "Local users can choose 2FA again. Existing authenticators will work as before. Anyone who skipped a second factor during the pause must sign in again.") +
      "<p>Single sign-on is unaffected.</p>" + confirm,
    pause ? "Pause 2FA" : "Enable 2FA",
    async values => {
      const result = await api("/identity/mfa/settings", {
        enabled: !pause, revision: policy.revision, ...values,
      }, "PUT");
      if (result.sign_in_required)
        return signIn("Two-factor authentication is available again. Please sign in again.");
      done(pause ? "Two-factor authentication paused" : "Optional two-factor authentication enabled");
    },
  );
}

async function manageFactor() {
  if (session.me.sso) return;
  const state = await api("/identity/mfa");
  if (state.available === false) {
    modal("Two-factor authentication", note("Your organization has paused 2FA for all local accounts.") +
      `<p>${state.enabled
        ? "Keep your authenticator and recovery codes. You’ll need them again when 2FA resumes."
        : "You can set up an authenticator when your organization enables 2FA again."}</p>`);
    return;
  }
  if (state.enabled) {
    form("Two-factor authentication",
      note(`Enabled. You have ${state.remaining} recovery codes left. Disabling removes them and signs out your other sessions.`) +
        password("Current password") + code,
      "Disable two-factor authentication", async values => {
        await api("/identity/mfa", {action:"disable", ...values});
        done("Two-factor authentication disabled");
      });
    return;
  }
  form("Set up two-factor authentication",
    note("Use an authenticator app to generate a six-digit code at sign-in.") + password("Current password"),
    "Start setup", async values => {
      const {seed} = await api("/identity/mfa", {action:"begin", ...values});
      form("Verify your authenticator",
        `<p>Add a time-based account for ${esc(session.me.username)} in your authenticator app. Enter this setup key within ten minutes.</p>
         <label>Setup key<input readonly class="secret" value="${esc(seed)}"></label>
         ${btn("copy","Copy key","copy")}<small id="copied" role="status"></small>
         <label>Six-digit code<input type="password" name="code" inputmode="numeric" pattern="[0-9]{6}" required autocomplete="one-time-code"></label>` +
          note("Verification signs out your other sessions."),
        "Verify and enable", async data => {
          const {codes} = await api("/identity/mfa", {action:"confirm", ...data});
          modal("Save your recovery codes",
            note("Store these single-use codes in a safe place. You will only see them once.") +
            textBlock(codes.join("\n")), btn("close","I saved my codes","check","primary"));
          window.dispatchEvent(new Event("relaydesk:refresh"));
        });
    });
}

async function sessions(all = false) {
  const data = await api("/identity/sessions" + (all ? "?all_users=true" : ""));
  modal(all ? "Organization sessions" : "Your sessions",
    note(data.idle_minutes ? `Idle timeout · ${data.idle_minutes} minutes. Background refresh does not count as activity.` : "Only the absolute session lifetime applies.") +
    data.sessions.map(s => row("monitor", s.username, `Started ${fmt(s.started_at)} · Last active ${fmt(s.last_active)} · Expires ${fmt(s.expires)}`,
      s.current ? tag("This session","blue") : btn((all ? "adminRevoke:" : "revoke:")+s.id,"Revoke"))).join(""));
}

async function revoke(id, all) {
  await api("/identity/sessions/"+id, {}, "DELETE");
  await sessions(all);
  toast("Session revoked");
}

async function reviews() {
  const {grants, days} = await api("/identity/reviews");
  modal("Access reviews",
    note(`Confirm access every ${days} days. Remove unnecessary access under Users or Members. Ask another admin to review your grants.`) +
    grants.map(g => row("shield-check", g.principal,
      [g.scope, g.kind, g.group_id, g.role, ...g.permissions,
       g.reviewed && `Reviewed by ${g.reviewer} on ${fmt(g.reviewed)}`].filter(Boolean).join(" · "),
      !g.due ? tag("Reviewed","green") : g.independent
        ? `<button type="button" data-review="${esc(g.grant_key)}">Confirm access</button>`
        : tag("Review due","gold"))).join(""));
  for (const button of document.querySelectorAll("dialog [data-review]")) {
    button.onclick = async () => {
      button.disabled = true;
      try {
        await api("/identity/reviews/"+button.dataset.review, {});
        await reviews();
      } catch (e) {
        button.disabled = false;
        toast(e.message);
      }
    };
  }
}

export const securityActions = {
  mfa: manageFactor,
  mfaSettings: organizationFactor,
  sessions: () => sessions(),
  allSessions: () => orgAdmin() && sessions(true),
  reviews: () => orgAdmin() && reviews(),
  revoke: id => revoke(id,false),
  adminRevoke: id => orgAdmin() && revoke(id,true),
  resetUser(id) {
    if (!orgAdmin()) return;
    const user = find("users",id);
    form("Reset password", note(`Invalidate the current password for ${user.username}, sign out all sessions and issue a single-use code for 15 minutes. Saved two-factor settings stay unchanged.`),
      "Issue reset code", async () => {
        const {token} = await api("/identity/reset/"+id, {});
        secret("Password reset", "One-time reset code", token,
          note("Share privately after verifying the user’s identity. Choose Reset password at sign-in."));
      });
  },
  redeemReset() {
    form("Reset password",
      '<label>Reset code<input name="token" type="password" required minlength="32" maxlength="128" autocomplete="off"></label>' +
        password("New password (12–128 characters)", "password", true),
      "Set password", async data => {
        await api("/identity/reset", data);
        closeModal();
        toast("Password changed. Sign in with your new password.");
      });
  },
};
