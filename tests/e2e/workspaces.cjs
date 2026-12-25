const { assert, mock, origin, state } = require("./console.cjs");

module.exports = async function workspaces(browser) {
  const page = await browser.newPage();
  const workspaces = [
    {
      id: 1,
      name: "Finance",
      permissions: ["admin", "content", "review", "run", "audit"],
    },
    { id: 2, name: "HR", permissions: [] },
  ];
  const errors = [];
  let suspended = false;
  let configured = false;
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", async (route, req) => {
    const { pathname } = new URL(req.url());
    if (!pathname.startsWith("/api/")) return mock(route, req);
    if (pathname === "/api/workspaces/1/settings/openai") {
      assert.equal(req.method(), "PUT");
      assert.equal(req.postDataJSON().api_key, "workspace-example");
      configured = true;
      return route.fulfill({ json: {} });
    }
    if (pathname === "/api/workspaces/1/members/7/suspend") {
      assert.deepEqual(req.postDataJSON(), { reason: "Transfer", revision: 3 });
      suspended = true;
      return route.fulfill({ json: { ok: true } });
    }
    assert.match(pathname, /^\/api\/(workspaces\/[12]\/)?state$/);
    const viewer = pathname.includes("/2/");
    const workspace = workspaces[Number(viewer)];
    return route.fulfill({
      json: {
        ...state,
        users: [],
        openai_configured: !viewer && configured,
        workspaces,
        me: {
          id: 9,
          username: "test",
          org_admin: false,
          role: viewer ? "viewer" : "admin",
          workspace_id: workspace.id,
          permissions: workspace.permissions,
        },
        access: viewer
          ? null
          : {
              workspace: { ...workspace, revision: 3 },
              roles: [],
              groups: [],
              accounts: [],
              computer_pools: [],
              members: [
                {
                  id: 7,
                  username: "maya",
                  source: "Direct",
                  role: "operator",
                  permissions: suspended ? null : ["run", "content"],
                  suspended: suspended ? "Transfer" : null,
                  queued: 1,
                  running: 1,
                },
              ],
            },
      },
    });
  });
  try {
    await page.goto(origin + "/#members");
    await page.click('[data-action="suspend:7"]');
    await page.fill('dialog input[name="name"]', "Transfer");
    await page.click('dialog button[type="submit"]');
    await page.waitForSelector('[data-action="restore:7"]');
    await page.click('nav [href="#settings"]');
    await page.click('[data-action="openai"]');
    await page.fill('dialog input[name="api_key"]', "workspace-example");
    await page.click('dialog button[type="submit"]');
    await page.waitForSelector("text=Key configured");
    await page.click('[data-action="spaces"]');
    await page.click('[data-action="switchSpace:2"]');
    await page.waitForURL(origin + "/?workspace=2#workflows");
    await page.waitForSelector('button:text-is("HR")');
    assert.equal(
      await page
        .locator(
          'nav [href="#members"],nav [href="#users"],nav [href="#audit"]',
        )
        .count(),
      0,
    );
    assert.doesNotMatch(await page.innerText("body"), /maya|Transfer/);
    await page.click('nav [href="#settings"]');
    await page.waitForSelector("text=Key missing");
    assert.equal(await page.locator('[data-action="openai"]').count(), 0);
    assert.deepEqual(errors, []);
  } finally {
    await page.close();
  }
};
