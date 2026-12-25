const {assert, origin, state, mock, signIn, signOut} = require("./console.cjs");

module.exports = async function versions(browser) {
  const page = await browser.newPage({viewport:{width:1440,height:980}});
  const capture = async name => {
    if (process.env.VERSION_SHOTS) {
      await page.mouse.move(1,1);
      await page.screenshot({path:"/shots/" + name + ".png", fullPage:true});
    }
  };
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const saved = structuredClone(state);
  const messages = ["Create invoice report", "Check supplier", "Open inbox", "Set the finance computer pool",
    "Add the CSV export step", "Require approval for the final report", "Check supplier and invoice number before export",
    "Include credit notes and extend the timeout"];
  function snapshot(version, comment) {
    const current = version === 8;
    const steps = [
      {name:"Open invoice inbox",instructions:"Open the invoice inbox."},
      {name:"Check invoice details",instructions:"Match the supplier and invoice number against the purchase order.\n" +
        (current ? "Include credit notes in the total." : "Exclude credit notes from the total.")},
      {name:"Export report",instructions:"Export a CSV with the invoice number, supplier" +
        (current ? ", amount and credit note reference." : " and amount.")},
    ];
    const definition = {kind:"computer", name:"Invoice reconciliation",timeout:current ? 180 : 120,
      max_steps:30,loop_detection:3,agent_ids:[1],require_approval:true,plan:{steps,result:"Return the report."}};
    return {version,definition,comment,actor:version % 2 ? "Mira Chen" : "Alex Morgan",
      created_at:new Date(Date.UTC(2026,11,15+version,10,42)).toISOString()};
  }
  const versions = messages.map((t,i) => snapshot(i+1,t));
  const f = {...versions[7].definition, id:1,enabled:true,skill_id:1,version:8};
  Object.assign(state,{openai_configured:true,agents:[{id:1,name:"Finance Mac",platform:"macos",enabled:true,online:true}],
    skills:[{id:1,kind:"computer",plan:f.plan}],workflows:[f]});
  let busy = false, conflict = false;
  signIn();
  try {
    await page.route("**/*", (route,req)=>{
      const url = new URL(req.url()).pathname;
      const ok = json => route.fulfill({json});
      if (url === "/api/workflows/1" && req.method() === "PUT") {
        assert.equal(req.postDataJSON().comment,"New instructions");
        assert.equal(req.postDataJSON().expected_version,9);
        Object.assign(f,{version:10});
        return ok(f);
      }
      if (!url.startsWith("/api/workflows/1/versions")) return mock(route,req);
      if (url.endsWith("/restore")) {
        assert.equal(req.method(),"POST");
        assert.deepEqual(req.postDataJSON(), {expected_version:8, reason:"Credit notes inflated the invoice totals."});
        const v = snapshot(9,req.postDataJSON().reason);
        versions.push({...v,actor:"Admin",restored_from:7});
        Object.assign(f,v.definition,{version:9,enabled:false});
        state.skills[0].plan = f.plan;
        return ok(f);
      }
      if (url.endsWith("versions")) {
        const before = Number(new URL(req.url()).searchParams.get("before")) || Infinity;
        const rows = versions.filter(v => v.version < before).reverse().slice(0, 5);
        return ok({current:conflict ? f.version + 1 : f.version, versions:rows});
      }
      return ok({...versions[Number(url.split("/").pop())-1],busy});
    });
    const action = key => page.click('[data-version-action="'+key+'"]');
    await page.goto(origin+"/#workflows/1");
    await page.waitForSelector("#step-tab");
    if (process.env.VERSION_SHOTS === "before") return await capture("before");
    await page.click("#version-tab");
    await page.waitForSelector(".version-entry");
    await capture("history");
    await action("view");
    await page.waitForSelector("dialog[open]");
    await page.keyboard.press("Escape");
    conflict = true;
    await action("older");
    await page.getByText("Workflow changed. Refresh and retry.").waitFor();
    assert.equal(await page.locator(".version-entry").count(), 5);
    conflict = false;
    await action("older");
    await page.waitForSelector(".version-entry:nth-child(8)");
    await action("compare:7");
    await page.waitForSelector(".version-compare");
    assert.equal(await page.locator(".version-grid .version-field").count(),3);
    await capture("compare");
    await page.selectOption('[data-side="Left"]',"6");
    await page.waitForSelector('[data-version-action="restore"]',{state:"detached"});
    await page.selectOption('[data-side="Left"]',"8");
    await page.waitForSelector('[data-version-action="restore"]');
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
    await action("back");
    await page.waitForSelector(".version-entry:nth-child(8)");
    await action("compare:6");
    await page.selectOption('[data-side="Right"]',"7");
    await page.getByRole("button", {name:/Restore v7/}).waitFor();
    await page.setViewportSize({width:1440,height:980});
    busy=true;
    await action("restore");
    await page.locator("#toast").filter({hasText:"Finish or cancel"}).waitFor();
    assert.equal(await page.locator("dialog[open]").count(),0);
    busy=false;
    await action("restore");
    await page.fill('dialog textarea[name="reason"]', "   ");
    await page.click("dialog button[type=submit]");
    await page.getByText("Enter a reason.").waitFor();
    await page.click('dialog form [data-action="close"]');
    await action("restore");
    await page.fill('dialog textarea[name="reason"]',"Credit notes inflated the invoice totals.");
    if (process.env.VERSION_SHOTS) await page.waitForSelector("#toast:empty",{state:"attached"});
    await capture("confirm");
    await page.click("dialog button[type=submit]");
    await page.waitForSelector(".version-success");
    await capture("restored");
    assert.match(await page.innerText(".toolbar"),/v9 · Paused/);
    await page.click("#step-tab");
    await page.fill("#instructions","Edited");
    assert.ok(await page.isDisabled("#version-tab"));
    await page.fill("#version-comment","New instructions");
    await page.click("#save-workflow");
    await page.locator(".toolbar").filter({hasText:"v10"}).waitFor();
    assert.deepEqual(errors,[]);
  } finally {
    await page.close();
    Object.assign(state,saved);
    signOut();
  }
};
