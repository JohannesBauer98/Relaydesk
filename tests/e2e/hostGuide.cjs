const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function hostGuide(browser) {
  const page = await browser.newPage({ viewport: { width: 900, height: 800 } });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const data = { ...state, me: { username: "test", role: "admin" }, hosts: [], agents: [], power: [] };
  await page.route("**/*", (route, req) => req.url().startsWith(origin + "/api/state?")
    ? route.fulfill({ json: data }) : mock(route, req));
  await page.goto(origin + "/#agents");
  await page.locator('[data-action="host"]').first().waitFor();
  await page.evaluate(async () => {
    const { computersActions } = await import("/features/computers/actions.js");
    computersActions.hostSetup();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async () => { throw new Error("Permission denied"); } },
      configurable: true,
    });
  });
  await page.getByText("Credentials and host security").click();
  assert.equal(await page.locator(".host-setup details[open]").evaluate(el =>
    getComputedStyle(el).paddingBottom), "14px");
  const staleCopy = await page.evaluate(async () => {
    const button = document.querySelector('[aria-label="Copy host.json"]');
    const provider = document.querySelector("dialog [name=example]");
    const copy = button.onclick();
    provider.selectedIndex = (provider.selectedIndex + 1) % provider.options.length;
    provider.dispatchEvent(new Event("change"));
    await copy;
    return document.getSelection().toString();
  });
  assert.equal(staleCopy, "");
  const provider = page.locator("dialog [name=example]");
  const ids = await provider.locator("option").evaluateAll(options => options.map(o => o.value));
  assert.ok(ids.includes("wol") && ids.includes("aws") && ids.includes("azure"));
  for (const id of ids) {
    await provider.selectOption(id);
    const example = JSON.parse(await page.innerText("#host-example"));
    const targets = Object.values(example.targets);
    assert.equal(targets.length, 1);
    assert.equal(targets[0].provider, id);
    assert.ok((await page.innerText("#host-operations")).length > 0);
  }
  await page.click('[aria-label="Copy host.json"]');
  await page.getByText("Copy the selection manually.").waitFor();
  await page.click(".host-back");
  assert.ok(await page.locator(".host-back").isDisabled());
  await page.click('[data-step="2"]');
  assert.match(await page.innerText("#host-command"), /--token-file host.token --config host.json/);
  await page.evaluate(() => {
    navigator.clipboard.writeText = async text => { window.fixtureText = text; };
  });
  await page.click('[aria-label="Copy Terminal command"]');
  await page.getByText("Copied.", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => window.fixtureText), await page.innerText("#host-command"));
  await page.click(".host-next");
  assert.equal(await page.locator("dialog[open]").count(), 0);

  await page.evaluate(async () => {
    const { session } = await import("/core/state.js");
    const { powerForm } = await import("/features/computers/power.js");
    const machine = { id: 11, name: "Test", platform: "linux", enabled: true };
    const targets = ["azure", "aws", "wol", "libvirt"].map(key => ({
      key, provider: key, status: "off",
      actions: key === "wol" ? ["wake"] : ["start", "resume", "suspend", "shutdown"],
    }));
    targets.push({ key: "paused", provider: "libvirt", status: "suspended", actions: ["resume"] });
    session.state.hosts = [1, 2].map(id => ({ id, name: "Host " + id, targets, enabled: true }));
    session.state.power = [{ agent_id: 12, host_id: 2, target: "aws" }];
    powerForm(machine);
  });
  const host = page.locator("dialog [name=host_id]");
  const target = page.locator("dialog [name=target]");
  assert.equal(await host.inputValue(), "");
  await host.selectOption("2");
  assert.equal(await target.locator('[value="aws"]').count(), 0);
  await host.selectOption("1");
  assert.equal(await target.inputValue(), "");
  for (const [key, label] of [["azure", "Deallocate"], ["aws", "Stop instance"], ["libvirt", "Shut down"]]) {
    await target.selectOption(key);
    assert.equal(await page.innerText('[name=idle_action] [value=shutdown]'), label);
    assert.ok(await page.locator("[name=idle_minutes]").isDisabled());
    await page.selectOption("[name=idle_action]", "suspend");
    assert.ok(await page.locator("[name=idle_minutes]").isEnabled());
  }
  await target.selectOption("paused");
  assert.equal(await page.locator("[name=auto_start]").count(), 0);
  assert.ok(await page.locator("[name=auto_resume]").isChecked());
  await target.selectOption("wol");
  assert.equal(await page.locator("[name=idle_action]").count(), 0);
  assert.match(await page.innerText("#power-options"), /Wake-on-LAN/);
  await target.selectOption("");
  assert.equal(await page.innerText("#power-options"), "");
  assert.deepEqual(errors, []);
  await page.close();
};
