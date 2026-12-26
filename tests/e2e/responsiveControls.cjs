const fs = require("node:fs");
const path = require("node:path");
const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function responsiveControls(browser) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true });
  page.setDefaultTimeout(5000);
  const agents = ["linux", "windows", "macos"].map((platform, i) => ({
    id: i + 1, name: "Lab " + i, platform, enabled: true, online: true,
    poll_mode: i === 2 ? "desktop" : "managed", approved_apps: [i ? "Reader.exe" : "/bin/reader"],
  }));
  const data = { ...state, me: { username: "test", role: "admin" }, agents,
    skills: [{ id: 1, kind: "computer", name: "Read", instructions: "Read" }],
    workflows: [{ id: 1, name: "Weekly", enabled: true, skill_id: 1, timeout: 60, agent_ids: [1, 2] }] };
  await page.route("**/*", (route, req) => {
    const { pathname } = new URL(req.url());
    if (pathname === "/api/state") return route.fulfill({ json: data });
    if (pathname === "/api/audit") return route.fulfill({ json: [] });
    return mock(route, req);
  });
  await page.goto(origin + "/#agents");
  // The entry stylesheet consists entirely of imports. Chrome only reports
  // rule usage for the children, so check that every import resolves as well.
  const imports = await page.evaluate(() => Array.from(document.styleSheets[0].cssRules, rule => ({
    path: new URL(rule.href, location.href).pathname,
    rules: rule.styleSheet?.cssRules.length ?? 0,
  })));
  const styles = path.resolve(__dirname, "../../apps/console/styles");
  const expected = fs.readdirSync(styles, { recursive: true })
    .filter(name => name.endsWith(".css")).map(name => "/styles/" + name.split(path.sep).join("/"));
  assert.deepEqual(imports.map(item => item.path).sort(), expected.sort());
  assert.ok(imports.every(item => item.rules > 0));
  const color = el => getComputedStyle(el).color;
  assert.equal(await page.locator(".desktop-mode.desktop").evaluate(color), "rgb(34, 95, 174)");
  await page.evaluate(() => { location.hash = "workflows/1"; });
  await page.click("#settings-tab");
  const inset = await page.locator(".connector button").first()
    .evaluate(el => getComputedStyle(el, "::before").left);
  assert.equal(inset, "-21px");
  for (const [platform, expected] of [["linux", "rgb(17, 113, 91)"], ["windows", "rgb(37, 93, 173)"]]) {
    const badge = page.locator('[data-os="' + platform + '"] .app-initial');
    assert.equal(await badge.evaluate(color), expected);
  }
  data.me.role = "viewer";
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  await page.click("#settings-tab");
  const second = page.locator(".panel .row + .row");
  assert.equal(await second.evaluate(el => getComputedStyle(el).paddingTop), "14px");
  assert.equal(await page.locator(".panel .app-entry").count(), 0);
  data.me.role = "admin";
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  await page.setViewportSize({ width: 300, height: 700 });
  await page.evaluate(() => { location.hash = "audit"; });
  assert.equal(await page.locator(".audit-bar").evaluate(el =>
    getComputedStyle(el).gridTemplateColumns.split(" ").length), 1);
  await page.close();
};
