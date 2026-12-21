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
  assert.equal(await p.locator("[data-pick]").count(), 2);
  await p.locator("[data-pick]").filter({hasText:"Preview"}).click();
  assert.equal(await p.innerText("#app-groups code"), paths[2]);
  assert.equal(await p.locator("[data-pick]").count(), 1);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.click("dialog form [data-action=close]");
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
