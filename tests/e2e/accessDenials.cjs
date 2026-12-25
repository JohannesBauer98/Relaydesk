const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function accessDenials(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const workspace = { id: 1, name: "Team A", permissions: ["admin"], revision: 6,
    cost_center: "Sales", monthly_budget: 29, estimated: 1 };
  const data = {
    ...state,
    me: { username: "test", role: "admin", workspace_id: 1, org_admin: true },
    workspaces: [workspace, { id: 2, name: "Team B", permissions: ["admin"] }],
    agents: [{ id: 3, name: "Computer", enabled: true }],
    workflows: [{ id: 4, name: "Weekly", agent_ids: [3], skill_id: 5 }],
    skills: [{ id: 5, name: "Report", kind: "computer" }],
    access: {
      workspace,
      roles: [{ name: "viewer", permissions: [] }],
      members: [
        { id: 6, username: "maria", source: "Direct", role: "viewer", permissions: [], queued: 1, running: 1 },
        { id: 9, username: "alex", queued: 2, running: 0, source: "Group", role: "viewer", expires_at: "2026-03-01T12:00:00Z" },
      ],
      groups: [{ external_id: "group", role: "viewer", label: "Staff", members: 2 }],
      accounts: [{ id: 7, name: "Robot", workflow_id: 4, enabled: true, owner: "maria" }],
      computer_pools: [{ id: 8, name: "Lab", agent_ids: [3] }],
    },
  };
  const writes = [];
  let allow = false;
  await page.route("**/*", async (route, req) => {
    const url = new URL(req.url());
    if (url.pathname === "/" && url.search === "?workspace=3") return route.fulfill({ status: 204 });
    if (url.pathname.endsWith("/state")) return route.fulfill({ json: data });
    if (req.method() !== "GET") {
      writes.push([req.method(), url.pathname + url.search, req.postDataJSON()]);
      if (allow && url.pathname === "/api/workspaces") return route.fulfill({ json: { id: 3 } });
      if (allow && url.pathname.endsWith("/rotate")) return route.fulfill({ json: { token: "fixture-only" } });
      return route.fulfill({ status: 403, json: { detail: "Denied by workspace" } });
    }
    return mock(route, req);
  });
  await page.goto(origin + "/#members");
  await page.locator('[data-action="grant:6"]').waitFor();
  await page.getByText("Inactive", { exact: true }).waitFor();
  await page.getByText(/Expires/).first().waitFor();
  for (const [section, label] of [["groups", "Staff"], ["accounts", "Robot"], ["roles", "viewer"], ["resources", "Lab"]]) {
    await page.click(`a[href="#members/${section}"]`);
    await page.locator("main").getByText(label, { exact: true }).first().waitFor();
  }
  for (const [action, id, method, path, body, fields = {}] of [
    ["grant", null, "PUT", "/members/a%2Bb", { role: "viewer", revision: 6, days: 7 }, { username: "a+b", days: "7" }],
    ["bindGroup", null, "PUT", "/group-bindings/new%20id", { role: "viewer", name: "Sample", revision: 6 }, { gid: "new id" }],
    ["suspend", 9, "POST", "/members/9/suspend", { reason: "Sample", revision: 6 }],
    ["suspend", 6, "POST", "/members/6/suspend", { reason: "Sample", revision: 6 }],
    ["budget", null, "PUT", "/budget", { cost_center: "Sales", monthly_budget: null }, { budget: "" }],
    ["grant", 6, "PUT", "/members/maria", { role: "viewer", revision: 6, days: null }],
    ["removeGrant", 6, "DELETE", "/members/6?version=6", {}],
    ["restore", 6, "DELETE", "/members/6/suspension?version=6", {}],
    ["bindGroup", 1, "PUT", "/group-bindings/group", { role: "viewer", name: "Staff", revision: 6 }],
    ["removeGroup", 1, "DELETE", "/group-bindings/group?version=6", {}],
    ["newRole", null, "POST", "/roles", { name: "Sample", permissions: ["run"] }],
    ["newPool", null, "POST", "/pools", { name: "Sample", agent_ids: [3] }],
    ["deletePool", 8, "DELETE", "/pools/8", {}],
    ["account", null, "POST", "/service-accounts", { name: "Sample", workflow_id: 4 }],
    ["rotateService", 7, "POST", "/service-accounts/7/rotate", {}],
    ["revokeService", 7, "DELETE", "/service-accounts/7", {}],
    ["budget", null, "PUT", "/budget", { cost_center: "Sales", monthly_budget: 29 }],
    ["copySkill", 5, "POST", "/skills/5/copy/2", { name: "Sample" }],
  ]) {
    await page.evaluate(async ([action, id]) => {
      const { workspaceActions } = await import("/features/workspaces/access.js");
      workspaceActions[action](id);
    }, [action, id]);
    const dialog = page.locator("dialog");
    if (await dialog.locator("input[name=name]").count()) await dialog.locator("input[name=name]").fill("Sample");
    for (const [key, value] of Object.entries(fields))
      await dialog.locator('input[name="' + key + '"]').fill(value);
    if (await dialog.locator("[type=checkbox]").count()) await dialog.locator("[type=checkbox]").first().check();
    await dialog.locator("[type=submit]").click();
    await dialog.getByText("Denied by workspace").waitFor();
    assert.deepEqual(writes.shift(), [method, "/api/workspaces/1" + path, body]);
    assert.ok(await dialog.locator("[type=submit]").isEnabled());
    await page.keyboard.press("Escape");
  }
  await page.evaluate(async () => (await import("/features/workspaces/access.js")).workspaceActions.resourceAccess(4));
  assert.match(await page.innerText("dialog"), /Robot/);
  await page.keyboard.press("Escape");
  allow = true;
  await page.click('a[href="#members/accounts"]');
  await page.click('[data-action="rotateService:7"]');
  await page.click('dialog [type=submit]');
  assert.equal(await page.inputValue("dialog .secret"), "fixture-only");
  assert.deepEqual(writes.shift(), ["POST", "/api/workspaces/1/service-accounts/7/rotate", {}]);
  await page.getByRole("button", { name: "Done" }).click();
  await page.locator(".secret").waitFor({ state: "detached" });

  data.access.accounts[0].enabled = false;
  data.access.computer_pools = [];
  workspace.monthly_budget = null;
  workspace.cost_center = "";
  data.me.workspace_id = 3;
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  await page.getByText("Revoked", { exact: true }).waitFor();
  assert.equal(await page.locator('[data-action="revokeService:7"]').count(), 0);
  await page.click('a[href="#members/resources"]');
  await page.getByText(/No budget/).waitFor();
  await page.evaluate(async () => (await import("/features/workspaces/access.js")).workspaceActions.resourceAccess(4));
  assert.match(await page.innerText("dialog"), /None/);
  await page.keyboard.press("Escape");
  await page.click('[data-action="spaces"]');
  await page.click('[data-action="newSpace"]');
  await page.fill('dialog input[name=name]', "Team C");
  // Verify the destination even if the new document is unavailable.
  const navigation = page.waitForResponse(r => r.url().includes("?workspace=3") && r.status() === 204);
  await page.click('dialog [type=submit]');
  await navigation;
  assert.equal(await page.inputValue("dialog [name=name]"), "Team C");
  assert.deepEqual(writes, [["POST", "/api/workspaces", { name: "Team C" }]]);
  assert.deepEqual(errors, []);
  await page.close();
};
