const { assert, origin, state, mock } = require("./console.cjs");

module.exports = async function versionRaces(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const data = { ...state, me: { username: "test", role: "admin" }, workflows: [
    { id: 1, skill_id: 3, name: "Report", agent_ids: [], version: 3, timeout: 60 },
  ] };
  await page.route("**/*", (route, req) => new URL(req.url()).pathname === "/api/state"
    ? route.fulfill({ json: data }) : mock(route, req));
  await page.goto(origin + "/#workflows/1");
  await page.locator("#version-tab").waitFor();
  const result = await page.evaluate(async () => {
    const { view } = await import("/core/state.js");
    const { closeModal } = await import("/components/modal.js");
    const { comparison } = await import("/features/workflows/versions.js");
    const { workflow } = await import("/features/workflows/detail.js");
    const editor = view.editor;
    const definition = { ...editor.data, kind: "computer" };
    const left = { version: 3, definition };
    const right = { version: 2, definition };
    const history = { current: 3, versions: [left, right] };
    const response = path => path.endsWith("versions") ? history : path.endsWith("/3") ? left : right;
    const original = window.fetch;
    const report = {};
    const click = key => document.querySelector('[data-version-action="' + key + '"]').onclick();
    try {
      editor.saving = true;
      report.saving = workflow((await import("/core/state.js")).session.state.workflows[0]);
      editor.saving = false;
      document.querySelector("#edit-text").click();
      const textForm = document.querySelector("dialog form");
      textForm.elements.text.value = "Another draft";
      view.editor = null;
      await textForm.onsubmit(new Event("submit"));
      report.staleText = textForm.querySelector("[role=alert]").textContent;
      closeModal();
      view.editor = editor;
      const reads = [];
      window.fetch = async path => {
        reads.push(path);
        return Response.json(response(path));
      };
      const tab = document.querySelector("#version-tab");
      const stale = tab.onclick();
      await tab.onclick();
      editor.dirty = true;
      await stale;
      report.ignored = !editor.history && reads.length === 1;
      editor.dirty = false;
      await tab.onclick();
      await click("view");
      report.snapshot = document.querySelector("dialog").textContent;
      closeModal();
      const compare = click("compare:2");
      editor.mode = "step";
      await compare;
      report.cancelled = !editor.comparison;
      editor.mode = "history";
      await click("compare:2");
      const staleCheck = click("restore");
      const pair = editor.comparison;
      editor.comparison = null;
      await staleCheck;
      report.closed = !document.querySelector("dialog").open;
      editor.comparison = pair;
      const summaries = [];
      const changes = [{}, { timeout: 120 }, { timeout: 120, name: "Other" }, { plan: { steps: [] } }];
      for (const change of changes) {
        pair.right.definition = { ...definition, ...change };
        await click("restore");
        summaries.push(document.querySelectorAll(".version-facts dd")[1].textContent);
        if (summaries.length < changes.length) closeModal();
      }
      report.summaries = summaries;
      view.editor = null;
      const form = document.querySelector("dialog form");
      form.elements.reason.value = "Valid reason";
      await form.onsubmit(new Event("submit"));
      report.error = form.querySelector("[role=alert]").textContent;
      report.restored = reads.some(path => path.endsWith("/restore"));
      const other = { ...definition, name: "Other", timeout: 90, max_steps: 40,
        loop_detection: 7, require_approval: true, plan: { steps: [], result: "Other" } };
      report.allChanged = comparison({ ...editor, comparison: { left, right: { ...right, definition: other } } });
    } finally { window.fetch = original; view.editor = editor; closeModal(); }
    return report;
  });
  assert.ok(result.ignored && result.cancelled && result.closed);
  assert.match(result.saving, /id="edit-text" disabled/);
  assert.match(result.snapshot, /Empty/);
  assert.match(result.staleText, /Workflow changed/);
  assert.deepEqual(result.summaries, ["No restorable differences", "1 setting", "2 settings", "1 step"]);
  assert.match(result.error, /Workflow changed/);
  assert.equal(result.restored, false);
  assert.doesNotMatch(result.allChanged, /Unchanged settings/);
  await page.close();
};
