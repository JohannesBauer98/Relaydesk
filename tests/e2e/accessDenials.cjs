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
      members: [{ id: 6, username: "maria", source: "Direct", role: "viewer", permissions: [] }],
      groups: [{ external_id: "group", role: "viewer", label: "Staff", members: 2 }],
      accounts: [{ id: 7, name: "Robot", workflow_id: 4, enabled: true, owner: "maria" }],
      computer_pools: [{ id: 8, name: "Lab", agent_ids: [3] }],
    },
  };
  const writes = [];
  await page.route("**/*", (route, req) => {
    const url = new URL(req.url());
    if (url.pathname.endsWith("/state")) return route.fulfill({ json: data });
    if (req.method() !== "GET") {
      writes.push([req.method(), url.pathname + url.search, req.postDataJSON()]);
      return route.fulfill({ status: 403, json: { detail: "Denied by workspace" } });
    }
    return mock(route, req);
  });
  await page.goto(origin + "/#members");
  await page.locator('[data-action="grant:6"]').waitFor();
  for (const [section, label] of [["groups", "Staff"], ["accounts", "Robot"], ["roles", "viewer"], ["resources", "Lab"]]) {
    await page.click(`a[href="#members/${section}"]`);
    await page.locator("main").getByText(label, { exact: true }).first().waitFor();
  }
  for (const [action, id, method, path, body] of [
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
    if (await dialog.locator("[type=checkbox]").count()) await dialog.locator("[type=checkbox]").first().check();
    await dialog.locator("[type=submit]").click();
    await dialog.getByText("Denied by workspace").waitFor();
    assert.deepEqual(writes.shift(), [method, "/api/workspaces/1" + path, body]);
    assert.ok(await dialog.locator("[type=submit]").isEnabled());
    await page.keyboard.press("Escape");
  }
  await page.evaluate(async () => (await import("/features/workspaces/access.js")).workspaceActions.resourceAccess(4));
  assert.match(await page.innerText("dialog"), /Robot/);
  assert.deepEqual(writes, []);
  assert.deepEqual(errors, []);
  await page.close();
};
