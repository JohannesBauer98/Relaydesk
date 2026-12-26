const {
  assert,
  mock,
  origin,
  password,
  signIn,
  signOut,
  state,
} = require("./console.cjs");

async function incremental(page) {
  await page.goto(origin + "/#workflows");
  await page.waitForSelector("nav");
  const result = await page.evaluate(async () => {
    const { sync } = await import("/sync.js");
    const { session } = await import("/core/state.js");
    const { skills, runs } = session.state;
    await sync();
    return [session.state.skills === skills, session.state.runs === runs,
      session.state.workflows[0].name];
  });
  assert.deepEqual(result, [true, true, "Updated"]);
  await page.click('[data-action="refresh"]');
  await page.waitForSelector('a:text-is("Sample")');
}

async function navigation(page) {
  await page.goto(origin + "/#audit/42");
  await page.waitForSelector("#history summary");
  const field = "#filters [name=run_id]";
  assert.equal(await page.inputValue(field), "42");
  await page.click('nav [href="#audit"]');
  await page.waitForSelector('#audit-export a:not([href*="run_id"])', {
    state: "attached",
  });
  assert.equal(await page.inputValue(field), "");
  await page.fill("#filters [name=q]", "sample");
  await page.waitForSelector('#audit-export a[href*="q=sample"]', {
    state: "attached",
  });
}

async function submit(page) {
  await page.goto(origin + "/#workflows");
  for (const body of ['{"id":', "{}", '{"id":0}']) {
    await page.route(
      "**/api/workflows/1/run",
      (route) => route.fulfill({ status: 202, body }),
      { times: 1 },
    );
    await page.click('[data-action="launch:1"]');
    await page.fill("dialog textarea", "sample");
    await page.click("dialog button[type=submit]");
    await page.waitForSelector("dialog [role=alert]:not(:empty)");
    assert.match(
      await page.innerText("dialog [role=alert]"),
      /Check Runs before retrying/,
    );
    await page.keyboard.press("Escape");
    await page.waitForSelector("dialog", { state: "hidden" });
  }
}

async function expired(page) {
  await page.goto(origin + "/#workflows");
  await page.waitForSelector("nav");
  let release;
  const paused = new Promise((resolve) => {
    release = resolve;
  });
  await page.route("**/api/slow", async (route) => {
    await paused;
    await route.fulfill({ status: 401, json: {} });
  });
  const pending = page.waitForRequest("**/api/slow");
  await page.evaluate(async () => {
    const { api } = await import("/core/api.js");
    window.oldRequest = api("/slow").catch(() => {});
  });
  await pending;
  await page.click(".account summary");
  await page.click('[data-action="logout"]');
  await page.fill("[name=username]", "admin");
  await page.fill("[name=password]", password);
  await page.click(".login button");
  await page.waitForSelector("nav");
  release();
  await page.evaluate(() => window.oldRequest);
  assert.equal(await page.locator("nav").count(), 1);
}

module.exports = async function recovery(browser) {
  const failures = [];
  for (const scenario of [navigation, submit, expired, incremental]) {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    signIn();
    await page.route("**/*", (route, req) => {
      if (new URL(req.url()).pathname !== "/api/state") return mock(route, req);
      const delta = new URL(req.url()).searchParams.get("since") === "sample";
      return route.fulfill({
        json: {
          ...state,
          me: state.users[0],
          revision: "sample",
          ...(delta ? { skills: undefined, runs: undefined } : {}),
          openai_configured: true,
          workflows: [
            {
              id: 1,
              name: delta ? "Updated" : "Sample",
              enabled: true,
              agent_ids: [],
              skill_id: 1,
            },
          ],
        },
      });
    });
    try {
      await scenario(page);
    } catch (error) {
      failures.push(scenario.name + " " + error);
    } finally {
      await page.close();
      signOut();
    }
  }
  assert.deepEqual(failures, []);
};
