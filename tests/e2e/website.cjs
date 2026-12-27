const assert = require("node:assert/strict");
const { readdirSync } = require("node:fs");
const path = require("node:path");

async function checkScreenshots(page, assets, english) {
  const manual = page.url().split("#")[0];
  const figures = await page.locator(".manual figure img").evaluateAll(images =>
    images.map(image => ({
      src: image.getAttribute("src"),
      section: image.closest("[data-tab], article").id,
    })));
  assert.ok(figures.length);
  assert.deepEqual(figures.map(item => item.src).sort(), assets);
  const dialog = page.getByRole("dialog");
  for (const { section, src } of figures) {
    await page.goto(manual + "#" + section);
    const figure = page.locator(`#${section} figure`).filter({ has: page.locator(`img[src="${src}"]`) });
    const image = figure.locator("img");
    await image.scrollIntoViewIfNeeded();
    await image.evaluate(img => img.decode());
    const alt = await image.getAttribute("alt");
    assert.ok(alt.trim() && (await figure.locator("figcaption").innerText()).trim(), src);
    assert.ok(await image.evaluate(img =>
      img.naturalWidth === Number(img.getAttribute("width")) &&
      img.naturalHeight === Number(img.getAttribute("height")) &&
      img.getBoundingClientRect().right <= innerWidth), src);
    const expand = figure.getByRole("button", { name: english ? /Enlarge image/ : /Bild vergrößern/ });
    await expand.press("Enter");
    await dialog.waitFor();
    assert.equal(await dialog.locator("img").getAttribute("src"), src);
    assert.equal(await dialog.locator("img").getAttribute("alt"), alt);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), src);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    assert.ok(await expand.evaluate(button => document.activeElement === button));
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  const image = page.locator(".manual figure img:visible");
  await image.click();
  await dialog.waitFor();
  assert.ok((await dialog.locator("img").boundingBox()).width > (await image.boundingBox()).width);
  await dialog.getByRole("button", { name: english ? /Close/ : /Schließen/ }).click();
  await dialog.waitFor({ state: "hidden" });
}

async function checkInterfaceGuide(page) {
  const { pages } = await import("../../apps/console/core/navigation.js");
  const { statusColors, statusName } = await import("../../apps/console/components/status.js");
  const links = await page.locator("#console a").allTextContents();
  for (const [label] of Object.values(pages)) {
    assert.ok(links.includes(label), label);
  }
  const statuses = await page.locator("#run-status b").allTextContents();
  for (const status of Object.keys(statusColors)) {
    assert.ok(statuses.includes(statusName(status)), status);
  }
  for (const [term, target] of [
    ["Check outcome", "#run-status"],
    ["Escalate now", "#inbox"],
    ["Concurrent starts", "#host-agents"],
    ["Copy to workspace", "#resources"],
    ["Show in Dock", "#agent-background"],
  ]) {
    const input = page.getByRole("searchbox");
    await input.fill(term);
    await input.press("Enter");
    assert.ok(await page.locator(target).isVisible(), term);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), term);
    const translation = await page.locator(".switch a:not([aria-current])").getAttribute("href");
    assert.ok(translation.endsWith(target), translation);
  }
}

module.exports = async function website(chrome) {
  const page = await chrome.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const root = path.resolve(__dirname, "../../apps/website");
  const origin = "https://website.example.test";
  const sections = ["", "docs/", "downloads/", "changelog/"];
  const routes = ["/", "/en/"].flatMap(home => sections.map(section => home + section));
  routes.push("/rechtliches/", "/en/legal/");
  const screenshots = readdirSync(path.join(root, "screenshots")).map(file => "/screenshots/" + file).sort();
  const assets = ["/style.css", "/home.css", "/site.js", "/network.svg", "/pool.svg", "/downloads.svg", "/logo.png", "/workflow.png", ...screenshots];
  await page.route("**/*", (route, req) => {
    const url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (assets.includes(url.pathname)) return route.fulfill({ path: path.join(root, url.pathname) });
    if (routes.includes(url.pathname) || ["/demo/", "/en/demo/"].includes(url.pathname)) {
      return route.fulfill({ path: path.join(root, url.pathname, "index.html") });
    }
    return route.fulfill({ status: 204 });
  });
  const styles = [];
  for (const route of routes) {
    await page.coverage.startCSSCoverage();
    await page.goto(origin + route);
    const english = route.startsWith("/en/");
    const home = english ? "/en/" : "/";
    assert.equal(await page.locator("html").getAttribute("lang"), english ? "en" : "de");
    const nav = page.locator("#navigation a");
    assert.deepEqual(await nav.evaluateAll(links => links.map(link => link.getAttribute("href"))),
      sections.map(section => home + section));
    assert.equal(await nav.first().textContent(), "Home");
    if (sections.some(section => route === home + section)) {
      assert.equal(await page.locator("#navigation [aria-current=page]").getAttribute("href"), route);
    }
    for (const width of [1280, 900, 801, 390]) {
      await page.setViewportSize({ width, height: 900 });
      if (width > 800) assert.ok(await nav.first().isVisible());
      assert.ok(await page.locator("h1").first().isVisible());
      assert.equal(await page.evaluate(() => getComputedStyle(document.body).boxSizing), "border-box");
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), route + " at " + width);
      assert.equal(await page.locator(".switch [aria-current]").getAttribute("href"), route);
      if (route.endsWith("/downloads/")) {
        const cards = page.locator(".agent-grid article");
        assert.deepEqual(await cards.locator("h3").allTextContents(), ["macOS", "Windows", "Linux X11", "CLI"]);
        const columns = await cards.evaluateAll(items =>
          new Set(items.map(item => item.getBoundingClientRect().left)).size);
        assert.equal(columns, width === 1280 ? 4 : width === 390 ? 1 : 2);
        assert.equal(await page.locator(".download .install").count(), 5);
      }
      if (route === home) {
        const pool = page.locator(".cu-pool");
        assert.ok(await pool.evaluate(el => el.scrollWidth <= el.clientWidth), "Pool overflow at " + width);
        const jobs = page.locator(".pool-jobs li:visible strong");
        const computers = ["Finance-01", "Finance-02", "Finance-03"];
        const single = page.locator("#pool-single");
        assert.deepEqual(await jobs.allTextContents(), computers);
        await single.check();
        assert.deepEqual(await jobs.allTextContents(), ["INV-2049", "Finance-02", "INV-2050"]);
        assert.ok(await page.locator("#workflow p .when-single").isVisible());
        assert.ok(await pool.locator(".when-single").isVisible());
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        await single.press("ArrowRight");
        assert.deepEqual(await jobs.allTextContents(), computers);
        assert.ok(await page.locator("#workflow p .when-parallel").isVisible());
        assert.ok(await pool.locator(".when-parallel").isVisible());
      }
      if (route.endsWith("/changelog/")) {
        const releases = page.locator(".history details");
        const older = releases.nth(1);
        assert.equal(await page.locator(".history details[open]").count(), 1);
        assert.ok(await releases.first().locator("ul").isVisible());
        await older.locator("summary").click();
        assert.ok(await older.locator("ul").isVisible());
        assert.ok(await releases.first().locator("ul").isVisible());
        await page.keyboard.press("Enter");
        assert.ok(await older.locator("ul").isHidden());
      }
      if (route === "/") {
        const primary = page.locator(".actions .btn.primary").first();
        await primary.hover();
        assert.equal(await primary.evaluate(el => getComputedStyle(el).backgroundColor), "rgb(81, 48, 194)");
        assert.equal(await primary.evaluate(el => getComputedStyle(el).color), "rgb(255, 255, 255)");
      }
    }
    if (route.endsWith("/changelog/")) {
      const older = page.locator(".history details").nth(1);
      const version = await older.getAttribute("id");
      await page.goto(origin + route + "#" + version);
      await older.locator("ul").waitFor();
      await page.reload();
      await older.locator("ul").waitFor();
    }
    if (route === home) {
      assert.equal(await page.locator("#downloads").count(), 0);
      assert.equal(await page.locator(".actions a").count(), 1);
      assert.equal(await page.locator(".ticket-demo, #ticket").count(), 0);
      assert.equal(await page.locator(".pool-start").getAttribute("href"), home + "docs/#first");
      assert.equal(await page.locator(".actions a").last().getAttribute("href"), home + "docs/");
      await page.locator(".menu").click();
      await page.locator("#navigation").waitFor();
      await page.keyboard.press("Escape");
      assert.ok(await page.locator("#navigation").isHidden());
      const translate = page.locator(".switch a:not([aria-current])");
      const other = english ? "/" : "/en/";
      const play = page.locator("#cu-play");
      const steps = page.locator(".cu-steps button");
      assert.ok(await page.locator("#cu-browser").isVisible());
      await play.click();
      assert.ok(await page.locator("#cu-source").isVisible());
      await play.click();
      assert.equal(await play.getAttribute("data-mode"), "paused");
      assert.equal(await translate.getAttribute("href"), other + "?step=0");
      await play.click();
      assert.equal(await play.getAttribute("data-mode"), "playing");
      await page.locator("#pending").waitFor({ timeout: 15000 });
      assert.equal(await play.getAttribute("data-mode"), "finished");
      for (const result of ["approved", "rejected"]) {
        await page.locator('[data-show="' + result + '"]').click();
        assert.ok(await page.locator("#" + result).isVisible());
        await page.locator('[data-show="pending"]').click();
        assert.ok(await page.locator("#pending").isVisible());
      }
      await play.click();
      assert.ok(await page.locator("#cu-source").isVisible());
      for (const example of ["address", "report", "shipment", "invoice"]) {
        const choice = page.locator('[data-example="' + example + '"]');
        await choice.click();
        assert.equal(await choice.getAttribute("aria-pressed"), "true");
        assert.equal(await play.getAttribute("data-mode"), "idle");
        assert.ok(await page.locator("#cu-browser").isVisible());
        assert.equal(await page.locator('[data-field="task"]').textContent(), await choice.getAttribute("data-task"));
        assert.equal(await page.locator('[data-field="pool"]').textContent(), await choice.getAttribute("data-pool"));
        if (example === "shipment") {
          assert.equal(await page.locator('[data-field="original"]').textContent(), english ? "In transit" : "Unterwegs");
          assert.equal(await page.locator('[data-field="value"]').textContent(), english ? "Delivered" : "Zugestellt");
        }
        if (example === "invoice") assert.equal(await translate.getAttribute("href"), other);
        for (const stage of [0, 1, 2, 3]) {
          const button = steps.nth(stage);
          await button.click();
          assert.equal(await button.getAttribute("aria-pressed"), "true");
          assert.equal(await page.locator("#desktop .cu-window:visible").count(), 1);
          assert.ok(await page.locator("#" + await button.getAttribute("aria-controls")).isVisible());
        }
        assert.ok(await page.locator("#pending").isVisible());
        assert.equal(await page.locator('[data-field="status"]').textContent(), await choice.getAttribute("data-status"));
        await page.locator('[data-show="approved"]').click();
        const prefix = example === "invoice" ? "?" : "?example=" + example + "&";
        assert.equal(await translate.getAttribute("href"), other + prefix + "decision=approved");
      }
      await page.locator(".privacy summary").click();
      assert.ok(await page.locator('.privacy a[href="' + home + 'docs/#openai"]').isVisible());
      const art = page.locator('#setup img[src="/network.svg"]');
      await art.scrollIntoViewIfNeeded();
      await art.evaluate(img => img.decode());
      assert.ok(await art.isVisible());
      await page.locator("#editor summary").click();
      for (const step of [1, 2, 0]) {
        await page.locator(".stages button").nth(step).click();
        assert.equal(await page.locator(".shot").getAttribute("data-view"), String(step));
        assert.equal(await page.locator(".stages p:visible").count(), 1);
      }
      await page.locator(".expand").click();
      await page.locator("dialog").waitFor();
      await page.keyboard.press("Escape");
      await page.locator("dialog").waitFor({ state: "hidden" });
    }
    if (route === home + "downloads/") {
      assert.equal(await page.locator('.download a[href$=".zip"]').count(), 5);
      assert.equal(await page.locator('.package-heading a[href*="SHA256SUMS"]').count(), 2);
      await page.locator(".menu").click();
      await page.locator('#navigation a[href="' + home + '"]').click();
      await page.locator("#workflow").waitFor();
    }
    if (route.endsWith("/docs/")) {
      await page.evaluate(() => {
        Object.defineProperty(navigator, "clipboard", { value: {
          writeText: async text => { window.copied = text; },
        } });
      });
      const ai = page.locator("#ai");
      assert.ok(await ai.isVisible());
      for (const [task, count] of [["setup", 3], ["desktop", 2], ["server", 1]]) {
        await ai.locator(`.tabs a[href="#ai-${task}"]`).click();
        const panel = page.locator("#ai-" + task);
        const url = await panel.locator("a").getAttribute("href");
        assert.ok(url.includes(english ? "/agents/v" : "/agents/de/v"));
        assert.ok(url.endsWith("/" + task + ".md"));
        assert.equal(await ai.locator("details:visible").count(), count);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        await panel.locator(".primary").click();
        assert.equal(await page.evaluate(() => window.copied), await panel.locator(".prompt").textContent());
        await panel.locator(".btn:not(.primary)").click();
        assert.equal(await page.evaluate(() => window.copied), url);
        assert.ok((await page.locator(".switch a:not([aria-current])").getAttribute("href")).endsWith("#ai-" + task));
      }
      await page.evaluate(() => {
        navigator.clipboard.writeText = async () => { throw new Error("Denied"); };
      });
      await ai.locator(".btn.primary:visible").click();
      assert.equal(await page.evaluate(() => getSelection().toString()), await ai.locator(".prompt:visible").textContent());
      await ai.locator("details:visible summary").click();
      await ai.locator('details:visible a[href="#server"]').click();
      await page.locator('#server a[href="#docker"]').click();
      assert.ok(await page.locator("#docker-files").isVisible());
      assert.deepEqual(await page.locator("#docker-files dl").first().locator("dt").allTextContents(),
        ["database.env", "app.env", "runtime.env"]);
      assert.ok(await page.locator("#docker-overrides").isHidden());
      const input = page.getByRole("searchbox");
      await input.fill(".env");
      await input.press("Enter");
      assert.ok(await page.locator("#docker-overrides").isVisible());
      assert.equal(await page.locator('#docker-overrides pre[data-shell=".env"]').textContent(), "RELAYDESK_PORT=8888");
      await input.fill("no_such_variable");
      assert.ok(await page.locator("#chapters [role=status]").isVisible());
      await input.fill("RELAYDESK_PORT");
      await input.press("Enter");
      assert.ok(await page.locator("#ref-RELAYDESK_PORT").isVisible());
      assert.equal(await input.inputValue(), "");
      assert.ok(await page.locator("#chapters").isHidden());
      await page.locator(".tools button").click();
      await page.locator('#chapters a[href="#agent"]').click();
      await page.locator('.tabs a[href="#agent-windows"]').click();
      assert.ok(await page.locator("#agent-windows").isVisible());
      assert.ok(await page.locator("#agent-macos").isHidden());
      await page.locator(".switch a:not([aria-current])").click();
      assert.ok(await page.locator("#agent-windows").isVisible());
      assert.equal(new URL(page.url()).hash, "#agent-windows");
      await page.goBack();
      await page.goBack();
      assert.ok(await page.locator("#agent-macos").isVisible());
      await checkInterfaceGuide(page);
      await checkScreenshots(page, screenshots, english);
    }
    styles.push(...await page.coverage.stopCSSCoverage());
  }
  for (const home of ["/", "/en/"]) {
    await page.goto(origin + home + "demo/?from=bookmark", { waitUntil: "commit" });
    await page.waitForURL(origin + home + "?from=bookmark#workflow");
    assert.ok(await page.locator("#workflow .pool-choice").isVisible());
    await page.goto(origin + home + "?from=bookmark#downloads", { waitUntil: "commit" });
    await page.waitForURL(origin + home + "downloads/?from=bookmark");
  }
  assert.deepEqual(errors, []);
  const sheet = styles.find(entry => entry.url.split("?")[0] === origin + "/style.css");
  assert.ok(sheet);
  const hits = new Uint8Array(sheet.text.length);
  for (const entry of styles.filter(item => item.url === sheet.url)) {
    for (const { start, end } of entry.ranges) hits.fill(1, start, end);
  }
  console.log(`Coverage file apps/website/style.css ${hits.reduce((a, b) => a + b, 0)}/${hits.length}`);
  await page.close();
};
