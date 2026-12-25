const { mock, origin, assert, signOut } = require("./console.cjs");
const fs = require("node:fs");
const { execFileSync } = require("node:child_process");

module.exports = async function diagnostics(browser) {
  signOut();
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    await page.route("**/*", mock);
    await page.goto(origin + "/?sso_error=private-marker");
    await page.fill("input[name=password]", "never-export-this");
    await page.click('[data-action="diagnostics"]');
    await page.click("summary:text-is('timeline.jsonl')");
    assert.match(await page.innerText("dialog"), /SSO_FAILED/);
    const [download] = await Promise.all([
      page.waitForEvent("download"), page.click("#save-report"),
    ]);
    const path = await download.path();
    execFileSync("python3", ["-m", "zipfile", "-t", path]);
    const data = fs.readFileSync(path).toString();
    assert.match(data, /SSO_FAILED/);
    assert.doesNotMatch(data, /private-marker|never-export-this/);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  } finally {
    await page.close();
  }
};
