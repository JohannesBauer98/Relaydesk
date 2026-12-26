const { assert, origin, password, unsafe, state, mock } = require("./console.cjs");

async function smoke(browser) {
  const p = await browser.newPage({ viewport: { width: 1290, height: 815 } });
  const errors = [];
  p.on("pageerror", (error) => errors.push(String(error)));
  p.setDefaultTimeout(5000);
  await p.route("**/*", mock);
  await p.goto(origin + "/?sso_error=1");
  await p.waitForSelector("#sso a");
  assert.equal(await p.getAttribute("#sso a", "href"), "/api/sso/start");
  assert.match(await p.innerText("#sso a"), /Microsoft Entra ID/);
  assert.match(
    await p.innerText(".login [role=alert]"),
    /Single sign-on failed/,
  );
  assert.equal(new URL(p.url()).search, "");
  const click = (a) => p.click('[data-action="' + a + '"]');
  const logout = async () => {
    await p.click(".account summary");
    await click("logout");
  };
  const nav = (a) => p.click('nav [href="#' + a + '"]');
  const checkTable = async (name, headers) => {
    const table = p.getByRole("table", { name, exact: true });
    assert.deepEqual(await table.getByRole("columnheader").allTextContents(), headers);
    const row = table.getByRole("row").nth(1);
    assert.equal(await row.getByRole("rowheader").count(), 1);
    assert.equal(await row.getByRole("cell").count(), headers.length - 1);
  };
  const workflowHeaders = ["Workflow", "Triggers", "Last run", "Status", "Actions"];
  const field = (n, v) => p.fill('[name="' + n + '"]', v);
  const submit = () => p.click("dialog button[type=submit]");
  const login = async (name) => {
    await field("username", name);
    await field("password", password);
    await p.click(".login button");
    await p.waitForSelector("nav");
  };
  const expectSecret = async (value) => {
    await p.waitForSelector(".secret");
    assert.equal(await p.inputValue(".secret"), value);
    await p.click("dialog .primary");
    assert.equal(await p.locator(".secret").count(), 0);
  };
  await login("admin");
  await click("agent");
  await field("name", "Mac mini");
  await p.selectOption("[name=platform]", "macos");
  await submit();
  await expectSecret("agent-token");
  assert.ok(!("mode" in state.agents[0]));
  await nav("agents");
  async function more(type, action) {
    await click("edit" + type + ":1");
    await p.click(".more-actions summary");
    await click(action + type + ":1");
  }
  await more("Computer", "view");
  assert.equal(await p.locator("dialog button").count(), 1);
  assert.deepEqual(await p.locator(".computer-table .flow-head span").allTextContents(),
    ["Computer", "Desktop mode", "Last seen", "Status", "Actions"]);
  await p.click(".pairing > summary");
  assert.match(await p.innerText("dialog"), /apps\/agent\/README\.md/);
  await p.click(".pairing summary:text('Selected apps')");
  await p.click(".pairing summary:text-is('Full desktop access')");
  assert.match(await p.innerText("dialog"), /--managed-apps/);
  const pairing = await p.innerText("dialog");
  assert.doesNotMatch(pairing, /--start-url/);
  for (const step of ["Verify and save", "App access", "Start agent", "Command line"])
    assert.ok(pairing.includes(step));
  assert.match(pairing, /--desktop\b/);
  assert.match(pairing, /--list-desktop-apps/);
  assert.doesNotMatch(pairing, /--desktop-app /);
  await p.keyboard.press("Escape");
  await click("editComputer:1");
  assert.equal(await p.locator('[data-action="power:1"]').count(), 1);
  assert.equal(await p.locator('[data-action="switch:1"], [data-action="rotate:1"]').count(), 2);
  assert.equal(await p.inputValue("[name=name]"), "Mac mini");
  assert.equal(await p.inputValue("[name=platform]"), "macos");
  assert.equal(await p.locator(".agent-download").count(), 0);
  await field("name", "Linux PC");
  await p.selectOption("[name=platform]", "linux");
  await submit();
  await p.waitForSelector("text=Linux PC");
  assert.equal(state.agents[0].platform, "linux");
  await more("Computer", "delete");
  assert.match(await p.innerText("dialog"), /Linux PC/);
  await p.click("dialog form [data-action=close]");
  assert.equal(state.agents.length, 1);
  await more("Computer", "delete");
  await submit();
  await p.waitForSelector("text=No computers registered");
  await click("agent");
  await field("name", "Mac mini");
  await p.selectOption("[name=platform]", "macos");
  await submit();
  await expectSecret("agent-token");
  await click("host");
  await field("name", "Office host");
  await field("max_running", "3");
  await p.selectOption("[name=example]", "aws");
  await submit();
  assert.equal(await p.inputValue(".secret"), "host-token");
  await p.click(".host-next");
  await p.waitForSelector("#host-example");
  assert.match(await p.innerText("#host-example"), /eu-central-1/);
  await p.evaluate(() => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {writeText: async text => { window.copiedExample = text; }},
    });
  });
  await p.getByRole("button", {name: "Copy host.json"}).click();
  assert.equal(await p.evaluate(() => window.copiedExample), await p.textContent("#host-example"));
  await p.evaluate(() => {
    delete window.copiedExample;
    delete navigator.clipboard;
  });
  const checks = {
    parallels: "prlctl list -a", hyperv: "Get-VM", wol: "broadcast", proxmox: "VM.PowerMgmt",
    vsphere: "vCenter", tart: "tart get", libvirt: "virsh dominfo", azure: "az login",
    redfish: "/redfish/v1/Systems", ipmi: "cipher suite 17", aws: "DescribeInstances",
  };
  assert.equal(await p.locator("[name=example] option").count(), Object.keys(checks).length);
  for (const [code, requirement] of Object.entries(checks)) {
    await p.selectOption("[name=example]", code);
    const example = JSON.parse(await p.innerText("#host-example"));
    const [target] = Object.values(example.targets);
    assert.equal(target.provider, code);
    assert.ok(Object.keys(target).length > 1);
    assert.ok((await p.innerText("#host-requirements")).includes(requirement));
    assert.match(await p.innerText("#host-operations"), code === "wol" ? /wake/ : /start/);
  }
  await p.click(".host-next");
  assert.match(await p.innerText("#host-command"), /--token-file host.token --config host.json/);
  await p.evaluate(() => Object.defineProperty(navigator, "clipboard", {configurable: true, value: undefined}));
  await p.getByRole("button", {name: "Copy Terminal command"}).click();
  assert.equal(await p.evaluate(() => window.getSelection().toString()), await p.textContent("#host-command"));
  await p.evaluate(() => { delete navigator.clipboard; });
  assert.match(await p.innerText("dialog"), /cloud-linux/);
  await p.click(".host-back");
  assert.equal(await p.inputValue("[name=example]"), "aws");
  await p.click('[data-step="0"]');
  assert.equal(await p.inputValue(".secret"), "host-token");
  await p.click('[data-step="2"]');
  await p.click(".host-next");
  assert.equal(await p.locator(".secret").count(), 0);
  await click("editHost:1");
  await p.click(".more-actions summary");
  await click("hostSetup");
  await p.waitForSelector("#host-example");
  assert.equal(await p.locator(".secret").count(), 0);
  await p.setViewportSize({width:320, height:740});
  await p.selectOption("[name=example]", "azure");
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await p.keyboard.press("Escape");
  await p.setViewportSize({width:1290, height:815});
  assert.deepEqual(await p.locator(".host-table .flow-head span").allTextContents(),
    ["Host", "Desktop mode", "Power control", "Last seen", "Status", "Actions"]);
  assert.match(await p.innerText(".provider-cell"), /Wake-on-LAN/);
  await more("Host", "view");
  assert.equal(await p.locator("dialog input[readonly]").count(), 2);
  assert.equal(await p.locator("dialog button").count(), 1);
  assert.equal(await p.locator("dialog script").count(), 0);
  await p.keyboard.press("Escape");
  await more("Host", "delete");
  assert.match(await p.innerText("dialog"), /Office host/);
  await p.click("dialog form [data-action=close]");
  assert.equal(state.hosts.length, 1);
  await click("editHost:1");
  assert.equal(await p.inputValue("[name=max_running]"), "3");
  await field("max_starts", "2");
  await submit();
  await p.waitForSelector("text=Host limits saved");
  assert.equal(state.hosts[0].max_starts, 2);
  await click("editHost:1");
  await p.click(".more-actions summary");
  await click("rotateHost:1");
  await submit();
  assert.equal(await p.inputValue(".secret"), "replacement");
  await p.keyboard.press("Escape");
  await p.waitForSelector(".secret", {state:"detached"});
  for (const enabled of [false, true]) {
    await click("editHost:1");
    await p.click(".more-actions summary");
    await click("enableHost:1");
    await submit();
    await p.waitForSelector(enabled ? "text=Host enabled" : "text=Host disabled");
    assert.equal(state.hosts[0].enabled, enabled);
  }
  await click("editComputer:1");
  await click("power:1");
  assert.equal(await p.inputValue("[name=target]"), "");
  await p.selectOption("[name=target]", "Office");
  assert.equal(await p.locator("[name=idle_action]").count(), 0);
  await p.check("[name=auto_start]");
  await submit();
  await p.waitForSelector("text=Power settings saved");
  await click("editHost:1");
  assert.equal(await p.locator('[data-action="deleteHost:1"]').count(), 0);
  assert.match(await p.innerText("dialog"), /Not reported/);
  await p.keyboard.press("Escape");
  assert.equal(state.power[0].idle_action, "none");
  assert.equal(state.power[0].auto_start, true);
  await click("editComputer:1");
  await click("power:1");
  await click("unlink:1");
  await submit();
  await p.waitForSelector("text=Target unlinked");
  assert.equal(state.power.length, 0);
  await click("editComputer:1");
  await click("power:1");
  for (const target of ["Cloud", "EC2"]) {
    await p.selectOption("[name=target]", target);
    assert.equal(await p.locator("[name=auto_resume]").count(), 0);
    await p.selectOption("[name=idle_action]", "shutdown");
  }
  await p.selectOption("[name=target]", unsafe);
  assert.equal(await p.locator("dialog script").count(), 0);
  await p.selectOption("[name=idle_action]", "suspend");
  await field("idle_minutes", "15");
  await submit();
  await p.waitForSelector("text=Suspended");
  assert.equal(await p.locator("main script").count(), 0);
  assert.equal(state.power[0].auto_resume, true);
  await click("editComputer:1");
  await click("power:1");
  assert.equal(await p.inputValue("[name=idle_minutes]"), "15");
  await p.click("dialog form [data-action=close]");
  state.openai_configured = true;
  await nav("workflows");
  await click("flow");
  assert.equal(await p.locator('nav [href="#skills"]').count(), 0);
  await p.fill("#workflow-name", "Search the public docs");
  await p.fill("#step-name", "Read documents");
  await p.fill("#instructions", "Read document titles.");
  assert.equal(await p.locator("[name=access]").count(), 0);
  await p.locator(".node").last().click();
  await p.check("#review");
  await p.click("#save-workflow");
  await p.waitForSelector("#edit-text");
  assert.deepEqual(state.workflows[0].agent_ids, [1]);
  assert.equal(state.skills[0].plan.steps[0].instructions, "Read document titles.");
  await p.locator(".node").first().click();
  await click("hookon:1");
  await submit();
  await expectSecret("webhook-secret");
  await click("schedule:1");
  await field("timezone", "Europe/Berlin");
  await field("input", "check schedule");
  await field("cron", "0 9 *");
  await submit();
  await p.waitForSelector("dialog [role=alert]:text('five-field')");
  await p.selectOption('[name="preset"]', "0 9 * * 1-5");
  await submit();
  await p.waitForSelector('[data-action="removeschedule:1"]');
  assert.equal(state.workflows[0].schedule.cron, "0 9 * * 1-5");
  assert.equal(state.workflows[0].schedule.timezone, "Europe/Berlin");
  assert.match(await p.innerText(".panel"), /Next run .*09:00/);
  await click("schedule:1");
  assert.equal(await p.inputValue('[name="input"]'), "check schedule");
  await field("cron", "5 15 * * *");
  assert.equal(await p.inputValue('[name="preset"]'), "custom");
  await submit();
  await p.waitForSelector("text=5 15 * * *");
  await click("email:1");
  await p.selectOption("[name=mailbox]", "support");
  await field("sender", "reports@example.org");
  await field("subject", unsafe);
  await field("input", "check email");
  await submit();
  await p.waitForSelector('[data-action="removeemail:1"]');
  assert.equal(state.workflows[0].email.input, "check email");
  assert.equal(state.workflows[0].email.input_mode, "fixed");
  assert.ok((await p.innerText(".panel")).includes(unsafe));
  assert.equal(await p.locator(".panel script").count(), 0);
  await click("email:1");
  assert.equal(await p.inputValue('[name="sender"]'), "reports@example.org");
  assert.equal(await p.inputValue("[name=mailbox]"), "support");
  await p.selectOption("[name=input_mode]", "subject");
  assert.ok(await p.isHidden("[name=input]"));
  await submit();
  await p.waitForSelector("text=Use subject as input");
  assert.equal(state.workflows[0].email.input, "");
  await nav("workflows");
  await p.waitForSelector(".workflows-list");
  await checkTable("Workflows", workflowHeaders);
  assert.equal(await p.inputValue("#flow-search"), "");
  assert.equal(await p.innerText(".flow-tabs [aria-pressed=true]"), "All 1");
  await p.fill("#flow-search", "missing");
  await p.waitForSelector("#no-flows");
  await p.fill("#flow-search", "support");
  await click("filter:2");
  await p.waitForSelector("#no-flows");
  await click("filter:0");
  await click("editFlow:1");
  await p.click("#settings-tab");
  assert.ok(await p.isChecked("[name=require_approval]"));
  await p.fill("#settings-name", "Updated workflow");
  await p.click("#save-workflow");
  await p.waitForSelector("#toast:text('Workflow saved')");
  await p.waitForSelector("h1:text-is('Updated workflow')");
  await p.locator(".node").first().click();
  assert.equal(state.workflows[0].email.mailbox, "support");
  assert.ok(state.workflows[0].schedule && state.workflows[0].webhook);
  await click("deleteFlow:1");
  await p.click("dialog form [data-action=close]");
  assert.equal(state.workflows.length, 1);
  await p.setViewportSize({ width: 375, height: 815 });
  assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
  for (const kind of ["schedule", "email"]) {
    await click("remove" + kind + ":1");
    await submit();
    await p.waitForSelector('[data-action="remove' + kind + ':1"]', {
      state: "detached",
    });
    assert.equal(state.workflows[0][kind], null);
  }
  const boxes = state.mailboxes;
  state.mailboxes = [];
  state.mail_provider = null;
  await click("refresh");
  await p.waitForSelector("text=Connect a mailbox");
  await p.click("#settings-tab");
  await p.click("#show-triggers");
  await click("email:1");
  await field("graph_mailbox", "finance@example.org");
  await field("secret", "discard");
  await p.selectOption("dialog [name=provider]", "imap");
  assert.equal(await p.inputValue("dialog [name=secret]"), "");
  await field("label", "Test inbox");
  await field("imap_host", "mail.example.org");
  await field("imap_username", "finance");
  await field("secret", "sample-mail");
  await field("sender", "reports@example.org");
  await field("input", "Check report");
  assert.ok(await p.locator("dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await submit();
  await p.waitForSelector('.trigger:has-text("Test inbox")');
  await click("email:1");
  assert.equal(await p.inputValue("dialog [name=secret]"), "");
  await field("label", "Renamed inbox");
  await submit();
  await p.waitForSelector('.trigger:has-text("Renamed inbox")');
  await click("removeemail:1");
  await submit();
  await p.waitForSelector('[data-action="removeemail:1"]', { state: "detached" });
  assert.deepEqual(state.mailboxes, []);
  await p.setViewportSize({ width: 1290, height: 815 });
  await click("launch:1");
  await field("input", "test query");
  await submit();
  await p.waitForSelector(".run");
  assert.ok((await p.innerText(".run")).includes(unsafe));
  await click("onlyAI");
  await p.waitForSelector("#history summary");
  assert.equal(await p.innerText("#run-cost"), "$0.0008");
  const completed = p.locator('[data-event="12"] summary');
  assert.match(await completed.innerText(), /121 tokens · \$0.0004/);
  assert.doesNotMatch(await p.innerText("#history"), /Estimated input cost/);
  await completed.click();
  assert.match(await p.innerText("#history"), /Estimated output cost/);
  assert.match(await p.innerText("#history"), /req_test/);
  assert.match(await p.innerText("#history pre"), /"store": false/);
  await p.setViewportSize({ width: 375, height: 815 });
  assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
  await p.setViewportSize({ width: 1290, height: 815 });
  assert.equal(await p.locator("#history details").count(), 4);
  assert.ok((await p.innerText("#history")).includes(unsafe));
  await p.click('a[href="#audit/1"]');
  await p.waitForSelector("#history summary");
  assert.equal(await p.inputValue("#filters [name=run_id]"), "1");
  await p.selectOption("#filters [name=range]", "24");
  await p.selectOption("#filters [name=outcome]", "succeeded");
  await p.fill("#filters [name=actor]", "system");
  await p.click('[aria-controls="advanced"]');
  await p.fill("#filters [name=workflow_id]", "3");
  await p.fill("#filters [name=agent_id]", "5");
  await p.fill("#filters [name=q]", unsafe);
  await p.waitForSelector("#history summary");
  assert.equal(await p.locator("#chips script").count(), 0);
  assert.ok((await p.innerText("#chips")).includes(unsafe));
  await p.click("#audit-export summary");
  for (const format of ["csv", "json"]) {
    const url = new URL(await p.locator(`#audit-export a[href$="${format}"]`).getAttribute("href"), origin);
    const params = url.searchParams;
    assert.ok(Math.abs(Date.now() - Date.parse(params.get("since")) - 86400000) < 10000);
    params.delete("since");
    assert.deepEqual(Object.fromEntries(params), {
      run_id: "1", workflow_id: "3", agent_id: "5", q: unsafe,
      actor: "system", outcome: "succeeded", before: "13", export: format,
    });
  }
  await p.click('[data-remove="actor"]');
  assert.equal(await p.inputValue("#filters [name=actor]"), "");
  await p.selectOption("#filters [name=range]", "custom");
  await p.fill("[name=since]", "2026-02-02T10:00");
  await p.fill("[name=until]", "2026-02-01T10:00");
  await p.waitForSelector("#history .note");
  assert.ok(await p.isHidden("#audit-export"));
  await p.fill("[name=until]", "2026-02-03T10:00");
  await p.waitForSelector("#history summary");
  const since = await p.evaluate(() => new Date("2026-02-02T10:00").toISOString());
  const csv = new URL(await p.locator("#audit-export a").first().getAttribute("href"), origin);
  assert.equal(csv.searchParams.get("since"), since);
  await click("clearEvents");
  await p.waitForSelector("#history summary");
  assert.equal(await p.locator("#chips button").count(), 0);
  assert.equal(await p.inputValue("#filters [name=range]"), "");
  assert.equal(await p.inputValue("#filters [name=run_id]"), "");
  await click("onlyAI");
  await p.waitForSelector("text=All events");
  await p.waitForSelector("#history summary");
  assert.equal(await p.locator("#history details").count(), 1);
  await p.click("#history summary");
  await p.click('#history [href="#runs/1"]');
  await p.waitForSelector(".run");
  state.runs[0].status = "queued";
  Object.assign(state.power[0], { run_id: 1, phase: "waiting", readiness: "locked", status: "running" });
  await click("refresh");
  await p.waitForSelector("text=Preparing computer");
  assert.match(await p.innerText(".run"), /Desktop locked/);
  state.runs[0].status = "pending";
  Object.assign(state.power[0], { run_id: null, phase: null, readiness: "ready" });
  await click("refresh");
  await p.waitForSelector("text=Preparing computer", {state: "detached"});
  await nav("approvals");
  await p.getByText("Review", { exact: true }).click();
  await click("approve:1");
  await submit();
  await p.waitForSelector("text=Approved");
  state.openai_configured = false; // Exercise initial key setup below.
  await p.reload();
  await p.setViewportSize({ width: 375, height: 815 });
  for (const page of [
    "users",
    "approvals",
    "agents",
    "audit",
    "settings",
    "workflows",
  ]) {
    await nav(page);
    await p.waitForSelector(`nav [aria-current][href="#${page}"]`);
    if (page === "workflows") await checkTable("Workflows", workflowHeaders);
    if (page === "settings") {
      assert.equal(await p.innerText("h1"), "Platform settings");
      assert.equal(await p.locator('main :is([data-action="password"], [data-action="logout"], [data-action="mfa"], [data-action="sessions"])').count(), 0);
      assert.ok((await p.innerText("main")).includes("Single sign-on"));
      assert.equal(await p.locator('[data-action^="mailbox"]').count(), 0);
      assert.doesNotMatch(await p.innerText("main"), /Mailbox connections/);
      await click("openai");
      await field("api_key", "sample-rejected");
      await p.click("#load-models");
      await p.waitForSelector('dialog [role=alert]:text("Check the API key")');
      await field("api_key", "sample-secret-1234");
      await p.click("#load-models");
      await p.selectOption("[name=model]", "dynamic-model");
      await submit();
      await p.waitForSelector('text=Key configured');
      await click("openai");
      assert.equal(await p.inputValue("[name=api_key]"), "");
      assert.match(await p.innerText("dialog"), /1234/);
      await p.waitForSelector("[name=model]:enabled");
      assert.equal(await p.inputValue("[name=model]"), "dynamic-model");
      await p.click("#replace-key");
      assert.ok(await p.isDisabled("[name=model]"));
      await field("api_key", "sample-discarded");
      await p.click("#replace-key");
      assert.equal(await p.inputValue("[name=api_key]"), "");
      await p.selectOption("[name=model]", "gpt-6-luna");
      await submit();
      await p.waitForSelector("text=Model · gpt-6-luna");
    }
    assert.equal(await p.evaluate(() => document.body.scrollWidth), 375);
  }
  await nav("users");
  for (const role of ["viewer", "operator"]) {
    await click("user");
    await field("username", role);
    await field("password", password);
    await p.selectOption('[name="role"]', role);
    await submit();
    await p.waitForSelector('h3:text-is("' + role + '")');
  }
  state.mailboxes = boxes;
  state.mail_provider = "graph";
  state.users.find((u) => u.username === "viewer").sso = true;
  for (const role of ["viewer", "operator"]) {
    await logout();
    await login(role);
    assert.equal(
      await p
        .locator(
          'nav [href="#users"], nav [href="#audit"], [data-action="flow"], [data-action="editFlow:1"], [data-action="deleteFlow:1"]',
        )
        .count(),
      0,
    );
    assert.equal(
      await p.locator('[data-action="launch:1"]').count(),
      Number(role === "operator"),
    );
    assert.equal(await p.locator(".flow-head").getByText("Timeout").count(), 1);
    assert.equal(await p.locator(".flow-head").getByText("Actions").count(), Number(role === "operator"));
    await p.click('a[href="#workflows/1"]');
    await p.locator(".workflow-pool").waitFor();
    assert.equal(await p.locator('[data-action="launch:1"]').count(), Number(role === "operator"));
    assert.equal(await p.locator('.node, [data-action="schedule:1"], [data-action="email:1"]').count(), 0);
    assert.equal(await p.locator("#instructions, [data-insert], #save-workflow").count(), 0);
    await nav("agents");
    await p.waitForSelector('nav [aria-current][href="#agents"]');
    await p.waitForSelector('[data-action="viewComputer:1"]');
    assert.equal(await p.locator('[data-action="editComputer:1"], [data-action="deleteComputer:1"]').count(), 0);
    assert.equal(await p.locator('[data-action="host"], [data-action="power:1"], [data-action="editHost:1"], [data-action="viewHost:1"], [data-action="deleteHost:1"]').count(), 0);
    await nav("settings");
    await p.waitForSelector('nav [aria-current][href="#settings"]');
    await p.click(".account summary");
    assert.ok(await p.locator('[data-action="sessions"]').isVisible());
    assert.ok(await p.locator('[data-action="logout"]').isVisible());
    for (const action of ["password", "mfa"])
      assert.equal(await p.locator(`[data-action="${action}"]`).count(), Number(role === "operator"));
    if (role === "viewer") assert.match(await p.innerText(".account-menu"), /identity provider/);
    await p.keyboard.press("Escape");
    assert.equal(await p.locator('[data-action="openai"]').count(), 0);
    assert.equal(await p.locator('[data-action="sso"]').count(), 0);
    assert.equal(await p.locator('[data-action^="mailbox"]').count(), 0);
    assert.doesNotMatch(await p.innerText("main"), /Microsoft Graph/);
  }
  await logout();
  await login("admin");
  await nav("agents");
  await click("editComputer:1");
  await click("power:1");
  await click("unlink:1");
  await submit();
  await p.waitForSelector("text=0 linked computers");
  await more("Host", "delete");
  await submit();
  await p.waitForSelector("text=No hosts connected");
  assert.equal(state.hosts.length, 0);
  await nav("workflows");
  await click("deleteFlow:1");
  await submit();
  await p.waitForSelector(".setup");
  assert.equal(state.workflows.length, 0);
  state.sso_enabled = false;
  await logout();
  await p.waitForSelector(".login");
  assert.equal(await p.locator("#sso a").count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    "Relaydesk console smoke passed in Chrome using mock API responses.",
  );
}

module.exports = smoke;
