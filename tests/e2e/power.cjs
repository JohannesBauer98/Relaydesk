/** Optional isolated Compose test. Only the guest claim and finish are simulated. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");
const { TEST_PROJECT, TEST_URL, RELAYDESK_CONFIG } = process.env;
assert.match(TEST_PROJECT || "", /^relaydesk-test-\d+$/);
assert.match(TEST_URL || "", /^http:\/\/127\.0\.0\.1:\d+$/);

async function test(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(20000);
  const local = (file) => path.join(RELAYDESK_CONFIG, file);
  const password = fs.readFileSync(local("app.env"), "utf8")
    .split("BOOTSTRAP_PASSWORD=")[1].trim();
  const click = (id) => page.click('[data-action="' + id + '"]');
  const submit = () => page.click("dialog button[type=submit]");
  await page.goto(TEST_URL + "/#agents");
  await page.fill("[name=username]", "admin");
  await page.fill("[name=password]", password);
  await page.click(".login button");
  await page.click('nav [href="#agents"]');
  await click("host");
  await page.fill("[name=name]", "Loopback broker");
  await page.selectOption("[name=example]", "wol");
  await submit();
  const token = await page.inputValue(".secret");
  await page.click("dialog .host-next");
  const config = JSON.parse(await page.innerText("#host-example"));
  config.targets.office.broadcast = "127.0.0.1";
  await page.click("dialog .host-next");
  await page.getByRole("button", {name: "Done", exact: true}).click();
  const post = async (endpoint, data, bearer) => {
    const response = await page.request.post(TEST_URL + "/api/" + endpoint, {
      data, headers: bearer ? {Authorization: "Bearer " + bearer} : {"X-Relaydesk": "1"},
    });
    assert.ok(response.ok(), endpoint + " failed with HTTP " + response.status());
    return response.json();
  };
  const worker = await post("agents", {name: "Loopback worker",platform: "linux"});
  fs.writeFileSync(local("host.token"), token, {mode:0o600});
  fs.writeFileSync(local("host.json"), JSON.stringify(config));
  const child = spawn("python3", ["-m","host","--url",TEST_URL,
    "--token-file",local("host.token"),"--config",local("host.json")], {stdio:"inherit"});
  try {
    const row = page.locator(".host-table .flow-row").filter({hasText: "Loopback broker"});
    await row.getByText("Online", {exact: true}).waitFor();
    const state = await (await page.request.get(TEST_URL + "/api/state")).json();
    const host = state.hosts.find((h) => h.name === "Loopback broker");
    await row.getByText("Wake-on-LAN").waitFor();
    await click("editHost:" + host.id);
    await page.click(".more-actions summary");
    await click("viewHost:" + host.id);
    await page.locator("dialog").getByText("Wake-on-LAN").waitFor();
    await click("close");
    await click("editComputer:" + worker.id);
    await click("power:" + worker.id);
    await page.selectOption("[name=host_id]", String(host.id));
    await page.waitForSelector("text=Send Wake-on-LAN");
    await page.check("[name=auto_start]");
    await submit();
    await page.waitForSelector("text=Power settings saved");
    const flow = await post("workflows", {name:"Loopback job",agent_ids:[worker.id],
      plan:{steps:[{name:"Read",instructions:"Read the title."}],result:"Return it."},timeout:60,require_approval:false});
    const run = await post("workflows/" + flow.id + "/run", {input:"Offline test"});
    await page.goto(TEST_URL + "/#runs/" + run.id);
    await page.waitForSelector("text=Waiting for agent", {timeout:30000});
    const claim = (readiness) => post("agent/claim", {platform:"linux",readiness}, worker.token);
    assert.equal((await claim("locked")).job, null);
    await page.waitForSelector("text=Desktop locked");
    const {job} = await claim("ready");
    assert.equal(job.id, run.id);
    assert.equal(job.instructions, "Read the title.\n\nReturn it.");
    await post("agent/finish", {id:job.id,lease:job.lease,result:"Loopback complete",error:""},worker.token);
    await page.waitForSelector("text=Loopback complete");
    await page.click('nav [href="#agents"]');
    await click("editComputer:" + worker.id);
    await click("power:" + worker.id);
    await click("unlink:" + worker.id);
    await submit();
    await row.getByText("0 linked computers").waitFor();
    await click("editHost:" + host.id);
    await page.click(".more-actions summary");
    await click("deleteHost:" + host.id);
    await submit();
    await row.waitFor({state: "detached"});
    console.log("Chrome / Compose / host / loopback Wake-on-LAN passed.");
  } finally {
    child.kill();
    fs.unlinkSync(local("host.token"));
    fs.unlinkSync(local("host.json"));
  }
}

(async () => {
  const browser = await chromium.launch({channel:"chrome"});
  try { await test(browser); } finally { await browser.close(); }
})().catch((error) => {console.error(error);process.exitCode=1;});
