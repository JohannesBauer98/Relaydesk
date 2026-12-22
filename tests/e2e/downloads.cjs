const { assert, origin, state, mock, signIn, signOut } = require("./console.cjs");

module.exports = async function downloads(browser) {
  signIn();
  for (const [platform, expected, touch] of [
    ["MacIntel", "macos", 0], ["Win32", "windows", 0], ["Linux x86_64", "linux", 0],
    ["MacIntel", "", 5], ["Unknown", "", 0], ["Android", "", 5],
  ]) {
    const p = await browser.newPage({ viewport: { width: 1290, height: 815 } });
    p.setDefaultTimeout(5000);
    await p.addInitScript(({ platform, touch }) => {
      Object.defineProperties(navigator, {
        userAgentData: { value: platform === "Android" ? {platform, mobile: true} : undefined },
        platform: { value: platform },
        maxTouchPoints: { value: touch },
      });
    }, { platform, touch });
    state.agent_packages = expected === "windows" ? ["windows"] : [];
    await p.route("**/*", mock);
    await p.goto(origin + "/#agents");
    await p.click('[data-action="agent"]');
    await p.fill('[name="name"]', "Studio 01");
    await p.locator('[name="name"]').blur();
    if (expected === "macos" && process.env.RELAYDESK_DOWNLOAD_IMAGE)
      await p.screenshot({path: process.env.RELAYDESK_DOWNLOAD_IMAGE});
    const selected = () => p.inputValue('[name="platform"]');
    assert.equal(await selected(), expected);
    const card = p.locator(".agent-download.detected");
    assert.equal(await card.count(), expected ? 1 : 0);
    for (const target of ["windows", "macos", "linux", "cli"]) {
      const url = "/api/agents/downloads/" + target +
        (state.agent_packages.includes(target) ? "" : "?source=true");
      assert.equal(await p.locator(`a[download][href="${url}"]`).count(), 1);
    }
    if (expected === "windows") {
      await p.route("**/api/agents/downloads/windows", route => route.fulfill({
        headers: {"Content-Disposition": "attachment; filename=Relaydesk-windows.zip"},
        contentType: "application/zip", body: "sample",
      }));
      const [download] = await Promise.all([p.waitForEvent("download"), card.click()]);
      assert.equal(download.suggestedFilename(), "Relaydesk-windows.zip");
      assert.equal(await p.inputValue('[name="name"]'), "Studio 01");
      assert.equal(state.agents.length, 0);
    }
    await p.selectOption('[name="platform"]', "linux");
    assert.equal(await selected(), "linux");
    if (expected) assert.ok((await card.getAttribute("href")).includes("/" + expected));
    await p.setViewportSize({width: 320, height: 640});
    assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
    await p.keyboard.press("Escape");
    assert.equal(await p.locator("dialog[open]").count(), 0);
    await p.close();
  }
  delete state.agent_packages;
  signOut();
};
