const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function creationRaces(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const data = { ...state, me: { username: "test", role: "admin" },
    agents: [{ id: 1, name: "Lab", enabled: true, platform: "linux" }] };
  await page.route("**/*", (route, req) => new URL(req.url()).pathname === "/api/state"
    ? route.fulfill({ json: data }) : mock(route, req));
  await page.goto(origin + "/#workflows/new");
  await page.fill("#workflow-name", "Draft");
  await page.click(".canvas > .node:first-of-type");
  await page.click('[data-trigger="webhook"]');
  await page.click('[data-trigger="webhook"][data-remove]');
  assert.equal(await page.locator("[data-remove]").count(), 0);
  await page.click("#discard");
  assert.equal(await page.inputValue("#workflow-name"), "");
  await page.locator("#instructions").waitFor();
  await page.fill("#workflow-name", "Saved");
  await page.fill("#step-name", "Read");
  await page.fill("#instructions", "Read title");
  data.agents[0].enabled = false;
  await page.evaluate(async () => (await import("/sync.js")).sync(true));
  await page.getByText("Review disabled computers in Workflow settings.").waitFor();
  await page.click("#settings-tab");
  await page.getByText("Register an enabled computer first.").waitFor();

  const results = await page.evaluate(async () => {
    const { session, view } = await import("/core/state.js");
    const { createWorkflow } = await import("/features/workflows/creation.js");
    const { render } = await import("/router.js");
    const editor = view.editor, fetch = window.fetch;
    const calls = [];
    editor.data.webhook = { enabled: true };
    const task = { name: editor.data.name };
    try {
      const save = document.querySelector("#save-workflow").onclick;
      editor.saving = true;
      render();
      const inert = document.querySelector(".creation").inert && document.querySelector(".editor").inert;
      await save();
      editor.saving = false;
      for (const stage of ["created", "trigger", "navigation", "failure"]) {
        view.editor = editor;
        window.fetch = async path => {
          if (path.includes("/state?")) return Response.json(session.state);
          calls.push([stage, path]);
          if (path === "/api/workflows") {
            if (stage === "created") view.editor = null;
            return Response.json({ id: stage === "navigation" ? 9 : 8 });
          }
          if (stage === "trigger") view.editor = null;
          return Response.json({ detail: "Not available" }, { status: 409 });
        };
        if (stage === "navigation") {
          const changed = new Promise(resolve => window.addEventListener("hashchange", resolve, { once: true }));
          await createWorkflow(editor, task);
          session.epoch++;
          await changed;
          if (document.querySelector("dialog").open) throw new Error("Stale warning");
        } else await createWorkflow(editor, task);
      }
      return { inert, calls };
    } finally { window.fetch = fetch; }
  });
  assert.equal(results.inert, true);
  assert.deepEqual(results.calls, [
    ["created", "/api/workflows"], ["trigger", "/api/workflows"], ["trigger", "/api/workflows/8/webhook"],
    ["navigation", "/api/workflows"], ["navigation", "/api/workflows/9/webhook"],
    ["failure", "/api/workflows"], ["failure", "/api/workflows/8/webhook"],
  ]);
  await page.getByText("Workflow created with trigger errors").waitFor();
  assert.match(await page.innerText("dialog"), /webhook: Not available/);
  assert.equal(await page.locator("dialog .secret").count(), 0);
  await page.close();
};
