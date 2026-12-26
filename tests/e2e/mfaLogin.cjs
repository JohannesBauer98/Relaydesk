const { assert, origin, password, mock, signOut } = require("./console.cjs");

module.exports = async function mfaLogin(browser) {
  signOut();
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
  page.setDefaultTimeout(5000);
  await page.route("**/*", mock);
  await page.route("**/api/sso/config", route => route.fulfill({ json: { enabled: false } }));
  await page.route("**/api/login", route => {
    const body = route.request().postDataJSON();
    assert.equal(body.username, "admin");
    if (body.password !== password || body.code === "invalid")
      return route.fulfill({ status: 401, json: { detail: "Invalid credentials" } });
    if (!body.code)
      return route.fulfill({
        status: 401, headers: { "X-Relaydesk-MFA": "required" },
        json: { detail: "Verification required" },
      });
    assert.equal(body.code, "sample-recovery");
    return route.fallback();
  });
  await page.goto(origin);
  const submit = () => page.click(".login [type=submit]");
  const code = page.locator(".login [name=code]");
  const denied = () => page.waitForSelector('.login [role=alert]:text("Invalid credentials")');
  await page.fill("[name=username]", "admin");
  await page.fill("[name=password]", "wrong");
  await submit();
  await denied();
  assert.equal(await code.count(), 0);

  const challenge = async () => {
    await page.fill("[name=username]", "admin");
    await page.fill("[name=password]", password);
    await submit();
    await page.waitForSelector('[autocomplete="one-time-code"]:focus');
    assert.equal(await page.locator("[name=password]").count(), 0);
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  };
  await challenge();
  await page.getByText("Back to sign in").click();
  assert.equal(await page.inputValue("[name=password]"), "");
  await challenge();
  await code.fill("invalid");
  await submit();
  await denied();
  assert.equal(await code.inputValue(), "");
  await code.fill("sample-recovery");
  await submit();
  await page.waitForSelector("nav");
  signOut();
  await page.close();
};
