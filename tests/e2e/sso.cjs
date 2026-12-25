const { assert, origin, state, mock, signIn, signOut } = require("./console.cjs");

module.exports = async function sso(browser) {
  const page = await browser.newPage({ viewport: { width: 1360, height: 940 } });
  page.setDefaultTimeout(5000);
  const previous = state.sso_enabled;
  state.sso_enabled = false;
  signIn();
  let provider = { mode: "environment", revision: 0, label: "Microsoft Entra ID",
    claim: "roles", required: "Relaydesk.User" };
  let required = false;
  await page.route("**/*", mock);
  await page.route("**/api/sso/config", route => route.fulfill({
    json: { enabled: true, required, label: "Company" }
  }));
  await page.route("**/api/sso/settings", route => {
    const req = route.request();
    if (req.method() === "GET") return route.fulfill({ json: provider });
    assert.equal(req.method(), "PUT");
    const {secret, ...body} = req.postDataJSON();
    assert.equal(body.revision, provider.revision);
    if (body.mode === "custom") {
      assert.equal(secret, "sample-value");
      assert.equal(body.redirect, origin + "/api/sso/callback");
    } else {
      assert.deepEqual(Object.keys(body).sort(), ["mode", "revision"]);
    }
    provider = {...body, revision: body.revision + 1};
    state.sso_enabled = provider.mode === "custom";
    return route.fulfill({ json: {revision: provider.revision} });
  });
  await page.goto(origin + "/#settings");
  const open = () => page.click('[data-action="sso"]');
  const mode = page.locator('dialog [name="mode"]');
  const submit = () => page.click('dialog [type="submit"]');
  await open();
  await mode.selectOption("custom");
  await page.fill('dialog [name="issuer"]', "https://login.microsoftonline.com/11111111-2222-3333-4444-555555555555/v2.0");
  await page.fill('dialog [name="client_id"]', "sample-client");
  await page.locator('dialog [name="client_id"]').blur();
  if (process.env.SSO_IMAGE) await page.screenshot({path: process.env.SSO_IMAGE});
  await page.fill('dialog [name="secret"]', "sample-value");
  await submit();
  await page.waitForSelector("dialog", {state:"hidden"});
  await page.setViewportSize({width:375, height:812});
  await open();
  assert.equal(await mode.inputValue(), "custom");
  assert.equal(await page.inputValue('dialog [name="secret"]'), "");
  assert.ok(await page.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await mode.selectOption("disabled");
  await submit();
  await page.waitForSelector("dialog", {state:"hidden"});
  assert.equal(provider.mode, "disabled");
  signOut();
  for (required of [false, true]) {
    await page.reload();
    await page.waitForSelector("#sso a");
    assert.equal(await page.locator(".login input").count(), required ? 0 : 3);
  }
  state.sso_enabled = previous;
  await page.close();
};
