const { assert, origin, state, mock, signIn, signOut } = require("./console.cjs");

async function managedApps(browser) {
  const p = await browser.newPage({ viewport: {width: 1360, height: 900} });
  p.setDefaultTimeout(5000);
  signIn();
  state.openai_configured = true;
  const paths = ["/System/Applications/Calculator.app", "/Applications/Sample Viewer.app",
    "/System/Applications/Preview.app", "/System/Applications/TextEdit.app"];
  state.agents = [{id: 1, name: "Office Mac", platform: "macos", enabled: true, online: true,
    poll_mode: "managed", desktop_apps: paths, manual_apps: {}, approved_apps: [paths[0]], desktop_readiness: "ready"}];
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
  await p.fill("[name=name]", "Unsaved");
  await p.click('[data-action="mode:1"]');
  assert.match(await p.innerText("dialog"), /full-screen screenshots/);
  await p.check('input[value="managed"]');
  assert.match(await p.innerText("dialog"), /last mode reported/);
  await p.getByText("Back to settings").click();
  assert.equal(await p.inputValue("[name=name]"), "Unsaved");
  assert.doesNotMatch(await p.innerText("dialog"), /1 of 4/);
  await p.click('[data-action="desktopApps:1"]');
  assert.doesNotMatch(await p.innerText("dialog"), /Detected apps|Sample Viewer|TextEdit/);
  assert.equal(await p.locator("dialog input[type=checkbox]").count(), 0);
  assert.deepEqual(await p.locator("#manual-apps code").allTextContents(), [paths[0]]);
  await p.click("#manual-apps button");
  assert.equal(await p.locator("#manual-apps .app-entry").count(), 0);
  for (const bad of ["https://example.com/Example.app", "file://host/Applications/Other.app",
                     "/Applications/../Other.app", "file:///Applications/a%2Fb.app", "file:///Applications/%ZZ.app"]) {
    await p.fill("#app-link", bad);
    await p.click("#add-app-link");
    assert.match(await p.innerText("#app-link-error"), /local/);
  }
  await p.fill("#app-link", "/Applications/Reader.app");
  await p.press("#app-link", "Enter");
  await p.click("#manual-apps button");
  assert.equal(await p.locator("#manual-apps .app-entry").count(), 0);
  await p.fill("#app-link", "file:///Applications/Microsoft%20Excel.app/");
  await p.click("#add-app-link");
  assert.equal(await p.innerText("#manual-apps code"), "/Applications/Microsoft Excel.app");
  await p.fill("#app-link", "/Applications/Microsoft Excel.app");
  await p.click("#add-app-link");
  assert.match(await p.innerText("#app-link-error"), /already/);
  await p.fill("#app-link", "");
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.setViewportSize({width:1360,height:900});
  for (const path of [paths[0], paths[2]]) {
    await p.fill("#app-link", "file://" + path);
    await p.click("#add-app-link");
  }
  await p.fill("#app-link", paths[2]);
  await p.click("#add-app-link");
  assert.match(await p.innerText("#app-link-error"), /already/);
  await p.fill("#app-link", "");
  await p.click("dialog button[type=submit]");
  await p.waitForSelector("dialog", {state:"hidden"});
  assert.deepEqual(state.agents[0].approved_apps, [paths[0], paths[2]]);
  await p.click('nav [href="#workflows"]');
  await p.click('[data-action="flow"]');
  assert.equal(await p.locator("[data-pick]").count(), 2);
  await p.locator("[data-pick]").filter({hasText:"Preview"}).click();
  assert.equal(await p.innerText("#app-groups code"), paths[2]);
  assert.equal(await p.locator("[data-pick]").count(), 1);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.click("dialog form [data-action=close]");
  for (const [platform, path, url] of [
    ["windows", "C:\\Windows\\System32\\notepad.exe", "file:///C:/Windows/System32/notepad.exe"],
    ["linux", "/usr/bin/evince", "file:///usr/bin/evince"],
  ]) {
    Object.assign(state.agents[0], {platform, desktop_apps:[path], manual_apps:null, approved_apps:[]});
    await p.goto(origin + "/#agents");
    await p.reload();
    await p.click('[data-action="editComputer:1"]');
    await p.click('[data-action="desktopApps:1"]');
    assert.equal(await p.locator("#manual-apps .app-entry").count(), 0);
    await p.fill("#app-link", "file:///tmp/other");
    await p.click("#add-app-link");
    assert.match(await p.innerText("#app-link-error"), /not reported/);
    await p.fill("#app-link", url);
    await p.click("#add-app-link");
    assert.equal(await p.innerText("#manual-apps code"), path);
    await p.click("dialog form [data-action=close]");
  }
  await p.close();
  signOut();
  Object.assign(state, {agents: [], skills: [], openai_configured: false});
}

module.exports = managedApps;
