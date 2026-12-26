const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function accountBoundaries(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const data = { ...state, openai_configured: true, me: { username: "test", role: "admin" } };
  let revoked = false, loads = 0;
  await page.route("**/*", (route, req) => {
    const url = new URL(req.url());
    const ok = json => route.fulfill({ json });
    switch (url.pathname) {
      case "/api/state": return ok(data);
      case "/api/sso/settings": return ok({ locked: true });
      case "/api/settings/openai/models": return ok({ models: ++loads === 1 ? [] : ["available"] });
      case "/api/identity/sessions":
        assert.equal(url.search, "");
        return ok({ sessions: [{ id: 1, current: true, username: "test" },
          ...revoked ? [] : [{ id: 2, username: "test" }]] });
      case "/api/identity/sessions/2":
        assert.equal(req.method(), "DELETE");
        revoked = true;
        return ok({});
      case "/api/identity/reviews":
        return ok({ days: 30, grants: [
          { principal: "Demo", permissions: [], reviewed: "2026-03-01", reviewer: "Alex" },
          { principal: "Self", permissions: [], due: true, independent: false },
          { principal: "Team", permissions: [], due: true, independent: true, grant_key: "team" },
        ] });
      case "/api/identity/reviews/team":
        return route.fulfill({ status: 409, json: { detail: "Review changed" } });
      default: return mock(route, req);
    }
  });
  await page.goto(origin + "/#settings");
  await page.locator("nav").first().waitFor();
  const open = (name, id) => page.evaluate(async ([name, id]) =>
    (await import("/actions.js")).action(name, id), [name, id]);
  const close = () => page.keyboard.press("Escape");
  const summaries = await page.evaluate(async () => {
    const { session, view } = await import("/core/state.js");
    const { listPage } = await import("/pages.js");
    const old = session.state;
    const user = session.me;
    const page = view.page;
    const render = name => { view.page = name; return listPage(); };
    try {
      session.state = { ...old, server_version: "1.0", model: null,
        users: [{ id: 1, username: "A", emergency: true }, { id: 2, username: "B", directory_blocked: true }],
        workflows: [{ id: 1, name: "Weekly", agent_ids: [], email: { mailbox: "removed" },
          webhook: true, schedule: {}, last_run: "2026-03-01T10:00:00Z", skill_id: 2 }],
        skills: [{ id: 2, plan: { steps: [{ name: "Read" }, { name: "Reply" }] } }],
        pending: [{ id: 1, status: "pending" }] };
      const accounts = render("users"), settings = render("settings"), agents = render("agents");
      const workflows = render("workflows");
      session.me = { username: "other", role: "viewer" };
      return { accounts, settings, agents, workflows, approvals: render("approvals") };
    } finally { session.state = old; session.me = user; view.page = page; }
  });
  assert.match(summaries.accounts, /Emergency admin/);
  assert.match(summaries.accounts, /Directory suspended/);
  assert.match(summaries.agents, /Server v1.0/);
  assert.match(summaries.settings, /Workspace model · Not set/);
  assert.match(summaries.workflows, /Mailbox unavailable/);
  assert.match(summaries.workflows, /2 actions/);
  assert.match(summaries.approvals, /Unassigned/);
  assert.match(summaries.approvals, /Details/);
  const account = page.locator(".account summary");
  const menu = page.locator(".account-menu");
  assert.ok(await menu.isHidden());
  await account.press("Enter");
  await page.keyboard.press("Tab");
  assert.ok(await menu.locator('[data-action="password"]:focus').isVisible());
  // A routine refresh can replace the shell while someone uses the menu.
  data.server_version = "1.0";
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  assert.ok(await menu.locator('[data-action="password"]:focus').isVisible());
  await page.keyboard.press("Enter");
  await page.getByLabel("Current password").waitFor();
  assert.ok(await menu.isHidden());
  await close();
  await page.locator(".account summary:focus").waitFor();
  await account.press("Space");
  await close();
  assert.ok(await menu.isHidden());
  await account.press("Enter");
  await menu.getByRole("button", { name: "Sign out" }).press("Tab");
  assert.ok(await menu.isHidden());
  await account.click();
  await page.click("h1");
  assert.ok(await menu.isHidden());
  await account.click();
  await menu.getByRole("button", { name: "Active sessions" }).click();
  await page.getByText("This session").waitFor();
  await page.getByText(/Only the absolute session lifetime/).waitFor();
  await page.click('[data-action="revoke:2"]');
  await page.getByText("Session revoked").waitFor();
  assert.equal(await page.locator('[data-action="revoke:2"]').count(), 0);
  await close();
  await open("reviews");
  await page.getByText(/Reviewed by Alex/).waitFor();
  await page.getByText("Review due").waitFor();
  await page.click("[data-review]");
  await page.getByText("Review changed").waitFor();
  assert.ok(await page.locator("[data-review]").isEnabled());
  await close();

  await open("sso");
  await page.getByText(/Your deployment requires SSO/).waitFor();
  assert.equal(await page.locator("dialog form").count(), 0);
  await close();
  await open("openai");
  await page.locator("dialog select").filter({ hasText: "No models available for this key" }).waitFor();
  assert.ok(await page.isDisabled("dialog [type=submit]"));
  await page.click("#load-models");
  await page.getByText(/is unavailable. Select another model/).waitFor();
  await page.click("#replace-key");
  await page.click("#load-models");
  assert.equal(loads, 2);
  assert.ok(await page.isDisabled("dialog [type=submit]"));
  await close();

  // Replacing a key invalidates both successful and failed in-flight lookups.
  const ignored = await page.evaluate(async () => {
    const { openaiForm } = await import("/features/settings/openai.js");
    const { closeModal } = await import("/components/modal.js");
    const fetch = window.fetch;
    const results = [];
    try {
      for (const response of [Response.json({ models: ["stale"] }), new Response("", { status: 500 })]) {
        let resume;
        window.fetch = () => new Promise(resolve => { resume = resolve; });
        openaiForm();
        document.querySelector("#replace-key").click();
        resume(response);
        await new Promise(resolve => requestAnimationFrame(() => resolve()));
        results.push([document.querySelector("dialog select").textContent,
          document.querySelector("dialog [role=alert]").textContent]);
        closeModal();
      }
    } finally { window.fetch = fetch; }
    return results;
  });
  assert.deepEqual(ignored, Array(2).fill(["Load models with your API key", ""]));
  await account.click();
  data.me = { username: "<b>alex</b>" + "x".repeat(48), role: "viewer", sso: true };
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  assert.ok(await menu.isHidden());
  assert.equal(await account.locator("strong").innerText(), data.me.username);
  for (const width of [940, 320]) {
    await page.setViewportSize({ width, height: 640 });
    await account.click();
    const box = await menu.boundingBox();
    assert.ok(box.x >= 0 && box.x + box.width <= width && box.y >= 0 && box.y + box.height <= 640);
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    await close();
  }
  for (const action of ["resetUser", "sso", "openai", "renameWorkspace"]) {
    await open(action, 1);
    assert.equal(await page.locator("dialog[open]").count(), 0, action);
  }
  await page.clock.install();
  await page.evaluate(async () => (await import("/components/modal.js")).toast("Temporary notice"));
  await page.getByText("Temporary notice").waitFor();
  await page.clock.fastForward(4501);
  assert.equal(await page.textContent("#toast"), "");
  await page.close();
};
