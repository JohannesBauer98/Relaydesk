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
  await p.fill("[name=step]", "Review PDF");
  await p.fill("[name=instructions]", "Read the title.");
  await p.fill("[name=name]", "Review incoming reports");
  for (const box of await p.locator("[name=agent]").all()) await box.check();
  const group = os => p.locator(`#app-groups [data-os="${os}"]`);
  const edit = p.locator("#app-dialog");
  const save = () => edit.locator("[type=submit]").click();
  const shot = async name => {
    if (process.env.APP_SCREENS)
      await p.screenshot({path: `docs/images/app-access-${name}.png`});
  };
  await p.click("dialog button[type=submit]");
  await p.waitForSelector('dialog [role=alert]:text("Add at least")');
  for (const [os, entries] of Object.entries(paths)) {
    for (const path of entries) {
      await group(os).locator("[data-add]").click();
      await edit.locator("input").fill(path);
      if (os === "windows") await shot("add");
      await save();
    }
  }
  await p.uncheck("[name=agent][value='2']");
  assert.ok(await group("macos").isHidden());
  await p.check("[name=agent][value='2']");
  assert.equal(await p.locator("dialog form > [role=alert]").innerText(), "");
  await shot("after");
  await group("linux").locator("[data-edit='1']").click();
  await edit.locator("input").fill(paths.linux[0]);
  await save();
  await edit.getByText("This app is already on the list.").waitFor();
  await edit.locator("input").fill("relative");
  await save();
  await edit.getByText(/Enter a full local path/).waitFor();
  await edit.locator("input").fill("/usr/bin/atril");
  await save();
  await group("linux").getByText("atril", {exact:true}).waitFor();
  await group("linux").locator("[data-edit='1']").click();
  await edit.locator("input").fill(paths.linux[1]);
  await shot("edit");
  await save();
  await group("linux").locator("[data-remove='1']").click();
  await shot("remove");
  await edit.getByText("Cancel").click();
  assert.equal(await group("linux").locator(".app-entry").count(), 2);
  await group("linux").locator("[data-remove='1']").click();
  await save();
  paths.linux.pop();
  assert.equal(await group("linux").locator(".app-entry").count(), 1);
  await p.click("dialog button[type=submit]");
  await p.waitForSelector(".node");
  assert.deepEqual(state.workflows[0].app_paths, paths);
  await p.click("#settings-tab");
  await p.waitForSelector(".app-list");
  if (process.env.APP_SCREENS) {
    await p.setViewportSize({width: 1380, height: 1100});
    await p.waitForSelector("#toast:empty", {state:"attached"});
    await shot("details");
  }
  await p.click("#edit-settings");
  assert.equal(await group("linux").locator("code").innerText(), paths.linux[0]);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await group("windows").locator("[data-edit]").click();
  await p.keyboard.press("Escape");
  await edit.waitFor({state: "detached"});
  await group("windows").locator("[data-edit]").waitFor();
  await p.selectOption("[name=access]", "local");
  await p.click("dialog button[type=submit]");
  await p.waitForSelector("dialog", {state:"hidden"});
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Workflow saved')");
  assert.equal(state.workflows[0].app_paths, null);
  await p.close();
  signOut();
  Object.assign(state, {agents: [], skills: [], workflows: [], openai_configured: false});
}

module.exports = appPermissions;
