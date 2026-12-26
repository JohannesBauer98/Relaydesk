const assert = require("node:assert/strict");
const path = require("node:path");

module.exports = async function website(chrome) {
  const page = await chrome.newPage();
  const root = path.resolve(__dirname, "../../apps/website");
  const origin = "https://website.example.test";
  const routes = ["/", "/en/", "/rechtliches/", "/en/legal/", "/changelog/", "/en/changelog/"];
  await page.route("**/*", (route, req) => {
    const url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/style.css") return route.fulfill({ path: path.join(root, "style.css") });
    if (url.pathname === "/network.svg") return route.fulfill({ path: path.join(root, "network.svg") });
    if (routes.includes(url.pathname)) {
      return route.fulfill({ path: path.join(root, url.pathname, "index.html") });
    }
    return route.fulfill({ status: 204 });
  });
  const styles = [];
  for (const route of routes) {
    await page.coverage.startCSSCoverage();
    await page.goto(origin + route);
    assert.equal(await page.locator("html").getAttribute("lang"), route.startsWith("/en/") ? "en" : "de");
    for (const width of [1280, 900, 390]) {
      await page.setViewportSize({ width, height: 900 });
      assert.ok(await page.locator("h1").first().isVisible());
      assert.equal(await page.evaluate(() => getComputedStyle(document.body).boxSizing), "border-box");
      if (route.endsWith("/changelog/")) {
        assert.equal(await page.locator("article:first-child small").count(), 1);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        assert.equal(await page.locator(".switch [aria-current]").getAttribute("href"), route);
      }
      if (route === "/") {
        const primary = page.locator(".actions .btn.primary").first();
        await primary.hover();
        assert.equal(await primary.evaluate(el => getComputedStyle(el).backgroundColor), "rgb(81, 48, 194)");
        assert.equal(await primary.evaluate(el => getComputedStyle(el).color), "rgb(255, 255, 255)");
      }
    }
    styles.push(...await page.coverage.stopCSSCoverage());
  }
  const sheet = styles.find(entry => entry.url === origin + "/style.css");
  assert.ok(sheet);
  const hits = new Uint8Array(sheet.text.length);
  for (const entry of styles.filter(item => item.url === sheet.url)) {
    for (const { start, end } of entry.ranges) hits.fill(1, start, end);
  }
  console.log(`Coverage file apps/website/style.css ${hits.reduce((a, b) => a + b, 0)}/${hits.length}`);
  await page.close();
};
