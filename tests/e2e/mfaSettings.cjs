const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function mfaSettings(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const data = {
    ...state,
    me: { username: "admin", role: "viewer", org_admin: true, workspace_id: 1 },
    users: [{ id: 2, username: "member", role: "operator", enabled: true, mfa: true }],
    mfa_policy: { enabled: true, revision: 1 },
    mfa_enrolled: true,
  };
  let signInRequired = false;
  const writes = [];
  await page.route("**/*", (route, req) => {
    const ok = json => route.fulfill({ json });
    const body = req.postDataJSON();
    switch (new URL(req.url()).pathname) {
      case "/api/workspaces/1/state": return ok(data);
      case "/api/identity/mfa/settings":
        assert.equal(req.method(), "PUT");
        writes.push(body);
        if (body.revision !== data.mfa_policy.revision)
          return route.fulfill({ status: 409, json: { detail: "Settings changed" } });
        data.mfa_policy = { enabled: body.enabled, revision: body.revision + 1 };
        return ok({ ...data.mfa_policy, sign_in_required: signInRequired });
      case "/api/identity/mfa":
        if (!body) return ok({ available: data.mfa_policy.enabled, enabled: data.mfa_enrolled, remaining: 8 });
        assert.equal(body.action, "disable");
        data.mfa_enrolled = false;
        return ok({});
      case "/api/sso/config": return ok({ enabled: false });
      default: return mock(route, req);
    }
  });
  const account = page.locator(".account summary");
  const personal = page.locator('[data-action="mfa"]');
  const toggle = page.locator('[data-action="mfaSettings"]');
  const submit = page.locator("dialog [type=submit]");
  const password = page.locator("dialog [name=password]");
  const code = page.locator("dialog [name=code]");
  const refresh = () => page.evaluate(async () => (await import("/sync.js")).sync(true));
  const close = () => page.keyboard.press("Escape");
  try {
    await page.goto(origin + "/?workspace=1#settings");
    await page.getByText("Optional", { exact: true }).waitFor();
    await toggle.click();
    await close();
    assert.equal(writes.length, 0);
    await toggle.click();
    await password.fill("demo");
    await code.fill("123456");
    data.mfa_policy.revision++;
    await submit.click();
    await page.getByText("Settings changed").waitFor();
    assert.equal(writes.shift().revision, 1);
    await close();
    await refresh();
    await toggle.click();
    await password.fill("demo");
    await code.fill("123456");
    await submit.click();
    await page.getByText("Paused", { exact: true }).waitFor();
    assert.deepEqual(writes.shift(), { enabled: false, revision: 2, password: "demo", code: "123456" });
    await account.click();
    await personal.getByText("Paused by organization").waitFor();
    await personal.click();
    await page.getByText(/Keep your authenticator/).waitFor();
    assert.equal(await page.locator("dialog form").count(), 0);
    await close();
    await page.locator('nav a[href="#users"]').click();
    await page.getByText(/MFA paused/).waitFor();
    await page.locator('nav a[href="#settings"]').click();
    await toggle.click();
    assert.equal(await code.count(), 0);
    await password.fill("demo");
    await submit.click();
    await page.getByText("Optional", { exact: true }).waitFor();
    assert.deepEqual(writes.shift(), { enabled: true, revision: 3, password: "demo" });

    // A workspace administrator without organization rights can manage only their own factor.
    data.me = { ...data.me, role: "admin", org_admin: false };
    await refresh();
    assert.equal(await toggle.count(), 0);
    await page.evaluate(async () => (await import("/actions.js")).action("mfaSettings"));
    assert.equal(await page.locator("dialog[open]").count(), 0);
    await page.setViewportSize({ width: 320, height: 740 });
    await account.click();
    await personal.getByText("On").waitFor();
    await personal.click();
    await password.fill("demo");
    await code.fill("123456");
    await submit.click();
    await page.waitForSelector("dialog", { state: "hidden" });
    await account.click();
    await personal.getByText("Off").waitFor();
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    await close();

    // SSO administrators can pause local 2FA without a local password.
    data.me = { ...data.me, org_admin: true, sso: true };
    await refresh();
    await account.click();
    assert.equal(await personal.count(), 0);
    await close();
    await page.evaluate(async () => (await import("/actions.js")).action("mfa"));
    assert.equal(await page.locator("dialog[open]").count(), 0);
    await toggle.click();
    assert.equal(await page.locator("dialog input").count(), 0);
    await submit.click();
    await page.getByText("Paused", { exact: true }).waitFor();
    assert.deepEqual(writes.shift(), { enabled: false, revision: 4 });

    data.me = { ...data.me, sso: false };
    await refresh();
    await account.click();
    await personal.click();
    await page.getByText(/You can set up an authenticator/).waitFor();
    assert.equal(await page.locator("dialog form").count(), 0);
    await close();
    data.mfa_enrolled = true;
    signInRequired = true;
    await refresh();
    await toggle.click();
    await password.fill("demo");
    await submit.click();
    await page.getByText(/Please sign in again/).waitFor();
    assert.equal(await account.count(), 0);
  } finally {
    await page.close();
  }
};
