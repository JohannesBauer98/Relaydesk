const { assert, origin, state, mock, signIn, signOut } = require("./console.cjs");

async function appPermissions(browser) {
  const p = await browser.newPage({ viewport: { width: 1380, height: 1000 } });
  p.setDefaultTimeout(5000);
  signIn();
  state.openai_configured = true;
  state.skills = [{ id: 1, name: "Read a PDF title", kind: "computer", instructions: "Read the title of the open document." }];
  const paths = {
    linux: ["/usr/bin/evince", "/usr/bin/okular"],
    macos: ["/System/Applications/Preview.app"],
    windows: ["C:\\Program Files\\SumatraPDF\\SumatraPDF.exe"],
  };
  state.agents = Object.keys(paths).map((platform, i) => ({
    id: i + 1, platform, name: ["Ubuntu VM", "Mac mini", "Windows VM"][i], enabled: true, online: true,
  }));
  await p.route("**/*", mock);
  await p.goto(origin + "/#workflows");
  const click = a => p.click(`[data-action="${a}"]`);
  await click("flow");
  await p.fill("#step-name", "Review PDF");
  await p.fill("#instructions", "Read the title.");
  await p.fill("#workflow-name", "Review incoming reports");
  await p.click("#show-settings");
  for (const box of await p.locator("[name=agent]").all()) await box.check();
  const policy = p.locator("#app-policy");
  const mac = policy.locator('[data-os="macos"]');
  const refresh = () => p.evaluate(() => window.dispatchEvent(new Event("relaydesk:refresh")));
  await mac.getByText("Not reported").waitFor();
  Object.assign(state.agents[1], {poll_mode: "managed", approved_apps: [], apps_reported_at: "2026-12-21T15:00:00Z"});
  await refresh();
  await mac.getByText(/No apps allowed/).waitFor();
  state.agents[1].approved_apps = paths.macos;
  await refresh();
  await mac.getByText("Preview", {exact: true}).waitFor();
  assert.equal(await policy.locator("input,button,select").count(), 0);
  await p.uncheck("[name=agent][value='2']");
  assert.ok(await mac.isHidden());
  await p.check("[name=agent][value='2']");
  Object.assign(state.agents[1], {poll_mode: "full", approved_apps: [], online: false});
  await refresh();
  await mac.getByText(/entire desktop/).waitFor();
  await mac.getByText(/Offline/).waitFor();
  assert.equal(await mac.locator(".app-entry").count(), 0);
  assert.equal(await policy.locator("input,button,select").count(), 0);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("body").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.click("#save-workflow");
  await p.waitForSelector("#edit-text");
  assert.ok(!("app_paths" in state.workflows[0]));
  await p.click("#settings-tab");
  await p.waitForSelector(".app-list");
  assert.equal(await p.locator('[data-action^="manageApps"]').count(), 0);
  state.workflows[0].app_paths = paths;
  await p.goto(origin + "/#workflows");
  await p.reload();
  await click("editFlow:1");
  await p.click("#settings-tab");
  await p.click("#edit-settings");
  await policy.getByText(/older workflow/).waitFor();
  await mac.getByText(/saved restrictions/).waitFor();
  assert.equal(await policy.locator("input,button,select").count(), 0);
  await p.close();
  signOut();
  Object.assign(state, {agents: [], skills: [], workflows: [], openai_configured: false});
}

module.exports = appPermissions;
