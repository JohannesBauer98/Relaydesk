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
  let revision = 3;
  let suspended = false;
  let configured = false;
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", async (route, req) => {
    const { pathname } = new URL(req.url());
    if (!pathname.startsWith("/api/")) return mock(route, req);
    if (pathname === "/api/workspaces/1/name") {
      assert.equal(req.method(), "PUT");
      const data = req.postDataJSON();
      assert.equal(data.revision, revision);
      if (data.name === "HR")
        return route.fulfill({ status: 409, json: { detail: "Name already in use" } });
      assert.equal(data.name, "Budget <b>Team</b>");
      workspaces[0].name = data.name;
      return route.fulfill({ json: { id: 1, name: data.name, revision: ++revision } });
    }
    if (pathname === "/api/workspaces/1/settings/openai/models") {
      assert.equal(req.method(), "POST");
      assert.deepEqual(req.postDataJSON(), { api_key: "workspace-example" });
      return route.fulfill({ json: { models: ["workspace-model"] } });
    }
    if (pathname === "/api/workspaces/1/settings/openai") {
      assert.equal(req.postDataJSON().model, "workspace-model");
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
              workspace: { ...workspace, revision },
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
    const busy = await page.evaluate(async () => {
      const dialog = document.querySelector("dialog");
      const form = dialog.querySelector("form");
      const fetch = window.fetch;
      let finish, submitted = 0;
      try {
        window.fetch = () => {
          submitted++;
          return new Promise(resolve => { finish = resolve; });
        };
        const first = form.onsubmit(new Event("submit"));
        form.requestSubmit();
        const prevented = !dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
        finish(Response.json({ detail: "Retry" }, { status: 409 }));
        await first;
        return { prevented, submitted, enabled: !form.querySelector("[type=submit]").disabled };
      } finally { window.fetch = fetch; }
    });
    assert.deepEqual(busy, { prevented: true, submitted: 1, enabled: true });
    await page.click('dialog button[type="submit"]');
    await page.waitForSelector('[data-action="restore:7"]');
    await page.click('nav [href="#settings"]');
    const rename = page.locator('[data-action="renameWorkspace"]');
    const input = page.getByLabel("Workspace name");
    const save = page.locator('#workspace-rename [type="submit"]');
    await rename.click();
    assert.ok(await save.isDisabled());
    await input.fill("   ");
    assert.ok(await save.isDisabled());
    await input.press("Escape");
    assert.equal(await page.innerText('[data-action="spaces"]'), "Finance");
    await rename.click();
    assert.equal(await input.inputValue(), "Finance");
    await input.fill("Unsubmitted");
    revision++;
    await page.click('[data-action="refresh"]');
    await page.waitForSelector('#workspace-rename [role="alert"]:text("Workspace changed")');
    assert.equal(await input.inputValue(), "Unsubmitted");
    assert.ok(await save.isDisabled());
    await page.click('[data-action="cancelRename"]');
    await rename.click();
    await input.fill("Unconfirmed");
    const failure = await page.evaluate(async () => {
      const { view } = await import("/core/state.js");
      const { render } = await import("/router.js");
      const { cancelRename } = await import("/features/settings/workspace.js");
      const fetch = window.fetch;
      let resume;
      try {
        window.fetch = () => new Promise(resolve => { resume = resolve; });
        const form = document.querySelector("#workspace-rename");
        const save = form.onsubmit(new Event("submit"));
        form.requestSubmit();
        cancelRename(render);
        const pending = view.rename?.saving;
        view.lastMarkup = "";
        render();
        resume(Response.json({ detail: "Not available" }, { status: 409 }));
        await save;
        return [pending, form.isConnected, document.activeElement.id];
      } finally { window.fetch = fetch; }
    });
    assert.deepEqual(failure, [true, false, "workspace-name"]);
    assert.equal(await input.inputValue(), "Unconfirmed");
    await page.getByText("Not available", { exact: true }).waitFor();
    await input.fill("HR");
    await save.click();
    await page.waitForSelector('#workspace-rename [role="alert"]:text("Name already in use")');
    await input.fill("  Budget <b>Team</b>  ");
    await page.setViewportSize({ width: 320, height: 800 });
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    await input.press("Enter");
    await rename.waitFor();
    assert.equal(await page.innerText('[data-action="spaces"]'), "Budget <b>Team</b>");
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.click('[data-action="openai"]');
    await page.fill('dialog input[name="api_key"]', "workspace-example");
    await page.click("#load-models");
    await page.selectOption("[name=model]", "workspace-model");
    await page.click('dialog button[type="submit"]');
    await page.waitForSelector("text=Key configured");
    await page.click('[data-action="spaces"]');
    assert.equal(await page.locator("dialog h3").first().innerText(), "Budget <b>Team</b>");
    await page.checkpointCoverage?.();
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
    await page.waitForSelector('main h3:text-is("HR")');
    assert.equal(await rename.count(), 0);
    await page.waitForSelector("text=Key missing");
    assert.equal(await page.locator('[data-action="openai"]').count(), 0);
    assert.deepEqual(errors, []);
  } finally {
    await page.close();
  }
};
