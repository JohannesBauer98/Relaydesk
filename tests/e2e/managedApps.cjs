const { assert, origin, state, mock, signIn, signOut } = require("./console.cjs");

async function managedApps(browser) {
  const p = await browser.newPage({ viewport: {width: 1360, height: 900} });
  p.setDefaultTimeout(5000);
  signIn();
  state.openai_configured = true;
  const paths = ["/System/Applications/Calculator.app", "/Applications/Sample Viewer.app",
    "/System/Applications/Preview.app", "/System/Applications/TextEdit.app"];
  state.agents = [{id: 1, name: "Office Mac", platform: "macos", enabled: true, online: true,
    poll_mode: "managed", apps_reported_at: "2026-12-21T15:00:00Z", approved_apps: [paths[0], paths[2]], desktop_readiness: "ready"}];
  state.skills = [{id: 1, name: "Read a document", kind: "computer", instructions: "Read the title."}];
  await p.route("**/*", mock);
  await p.goto(origin + "/#agents");
  await p.click('[data-action="editComputer:1"]');
  assert.equal(await p.innerText(".mode-cell"), "Managed desktop apps");
  for (const width of [320, 1360]) {
    await p.setViewportSize({width, height: 900});
    const footer = p.locator("dialog form .buttons");
    assert.ok(await footer.evaluate(el => {
      const centers = [...el.children].map(c => c.offsetTop + c.offsetHeight / 2);
      return el.scrollWidth <= el.clientWidth && Math.max(...centers) - Math.min(...centers) < 2;
    }));
  }
  assert.equal(await p.locator('[data-action="mode:1"]').count(), 0);
  assert.match(await p.innerText("dialog"), /Read only/);
  await p.click('[data-action="desktopApps:1"]');
  assert.match(await p.innerText("dialog"), /Last synced/);
  assert.doesNotMatch(await p.innerText("dialog"), /Sample Viewer|TextEdit/);
  assert.deepEqual(await p.locator("#app-report code").allTextContents(), [paths[0], paths[2]]);
  assert.equal(await p.locator("dialog form, dialog input").count(), 0);
  await p.setViewportSize({width:320,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.setViewportSize({width:1360,height:900});
  await p.click('dialog [data-action=close]');
  await p.click('nav [href="#workflows"]');
  await p.click('[data-action="flow"]');
  const pick = name => p.locator("[data-pick]").filter({hasText:name});
  const sync = () => p.evaluate(() => window.dispatchEvent(new Event("relaydesk:refresh")));
  assert.ok(await p.locator("[name=access]").isHidden());
  assert.equal(await p.locator("[data-add]").count(), 0);
  await p.fill("[name=name]", "Open document");
  await pick("Preview").click();
  assert.equal(await pick("Preview").getAttribute("aria-pressed"), "true");
  await p.setViewportSize({width:320,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  state.agents[0].approved_apps = [];
  await sync();
  await p.getByText(/No longer allowed/).waitFor();
  await p.click("dialog button[type=submit]");
  await p.getByText(/No selected macOS computer/).waitFor();
  await pick("Preview").click();
  await p.getByText("No apps allowed yet").waitFor();
  assert.match(await p.innerText(".no-grants"), /Relaydesk Agent.*Office Mac/);
  state.agents[0].approved_apps = [...paths, "/Applications/A.app", "/Applications/B.app", "/Applications/C.app"];
  await sync();
  await p.fill("#app-groups input", "preview");
  assert.equal(await p.locator("[data-pick]:visible").count(), 1);
  await pick("Preview").click();
  await p.fill("#app-groups input", "");
  for (let i = 0; i < 5; i++) {
    await p.locator('[data-pick][aria-pressed=false]').first().click();
  }
  assert.equal(await p.locator("[data-pick]:disabled").count(), 1);
  assert.equal(await p.inputValue("[name=name]"), "Open document");
  await p.click("dialog form [data-action=close]");
  state.agents[0].approved_apps = [paths[0], paths[2]];
  state.agents.push({...state.agents[0], id:2, name:"Second Mac", approved_apps:[paths[2],paths[3]]});
  await p.reload();
  await p.click('[data-action="flow"]');
  for (const box of await p.locator("[name=agent]").all()) await box.check();
  await pick("Calculator").click();
  assert.ok(await pick("TextEdit").isDisabled());
  await pick("Preview").click();
  assert.match(await p.innerText(".app-match"), /1 of 2/);
  await p.fill("[name=name]", "Shared pool");
  await p.click("dialog button[type=submit]");
  await p.waitForSelector(".node");
  assert.deepEqual(state.workflows[0].app_paths, {macos:[paths[0],paths[2]]});
  state.workflows = [];
  state.agents.pop();
  for (const platform of ["windows", "linux"]) {
    Object.assign(state.agents[0], {platform, online:false, approved_apps:[]});
    await p.goto(origin + "/#agents");
    await p.reload();
    await p.click('[data-action="editComputer:1"]');
    await p.click('[data-action="desktopApps:1"]');
    assert.match(await p.innerText("dialog"), /No apps allowed/);
    assert.match(await p.innerText("dialog"), /Offline/);
    await p.click("dialog [data-action=close]");
  }
  await p.close();
  signOut();
  Object.assign(state, {agents: [], skills: [], openai_configured: false});
}

module.exports = managedApps;
