const {assert, origin, mock, state, signIn, signOut} = require("./console.cjs");

module.exports = async function identity(browser) {
  const page = await browser.newPage({viewport:{width:375,height:812}});
  page.setDefaultTimeout(5000);
  signIn();
  const original = state.users;
  state.users = [original[0], {id: 2, username:"alex", role:"viewer", enabled:true}];
  let revoked = false, reviewed = false, reset = false;
  await page.route("**/*",mock);
  await page.route("**/api/identity/**", route => {
    const req = route.request();
    const path = req.url().split("/identity/")[1];
    const body = req.postDataJSON();
    const ok = json => route.fulfill({json});
    if (path === "mfa") {
      if (!body) return ok({enabled:false});
      if (body.action === "begin") return ok({seed:"test-seed"});
      assert.equal(body.code,"123456");
      return ok({codes:["test-recovery"]});
    }
    if (path.startsWith("sessions?")) return ok({idle_minutes:30,sessions:revoked?[]:[
      {username:"alex",id:2,started_at:"2026-01-01",last_active:"2026-01-01",expires:"2026-01-02"}
    ]});
    if (path === "sessions/2") {
      assert.equal(req.method(),"DELETE");
      revoked=true;
      return ok({});
    }
    if (path==="reviews") return ok({days:90,grants:[{
      principal:"alex",due:!reviewed,independent:true,grant_key:"fixture",kind:"Direct",
      permissions:[],scope:"Default",role:"viewer"
    }]});
    if (path==="reviews/fixture") {
      reviewed=true;
      return ok({});
    }
    if (path==="reset/2") return ok({token:"x".repeat(48)});
    assert.equal(path,"reset");
    assert.equal(body.token,"x".repeat(48));
    reset=true;
    return ok({});
  });
  const click = action => page.click('[data-action="'+action+'"]');
  const submit = () => page.click("dialog [type=submit]");
  await page.goto(origin+"/#workflows");
  await page.click(".account summary");
  await click("mfa");
  assert.equal(await page.locator(".account[open]").count(), 0);
  await page.fill('dialog [name=password]',"sample");
  await submit();
  await page.fill('dialog [name=code]',"123456");
  await submit();
  await page.waitForSelector('dialog pre:text("test-recovery")');
  await click("close");
  await page.goto(origin+"/#users");
  await click("reviews");
  await page.click("[data-review]");
  await page.waitForSelector('dialog :text("Reviewed")');
  assert.ok(reviewed);
  await click("close");
  await click("allSessions");
  await click("adminRevoke:2");
  await page.waitForSelector("dialog .row",{state:"detached"});
  assert.ok(revoked);
  await click("close");
  await click("resetUser:2");
  await submit();
  assert.equal(await page.inputValue(".secret"),"x".repeat(48));
  await click("close");
  signOut();
  await page.reload();
  await click("redeemReset");
  await page.fill('dialog [name=token]',"x".repeat(48));
  await page.fill('dialog [name=password]',"new-sample-password");
  await submit();
  await page.waitForSelector("dialog",{state:"hidden"});
  assert.ok(reset);
  state.users=original;
  await page.close();
};
