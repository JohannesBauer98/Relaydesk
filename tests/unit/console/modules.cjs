const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { test } = require("node:test");

function check(files) {
  const cwd = fs.mkdtempSync(path.join(os.tmpdir(), "relaydesk-modules-"));
  try {
    for (const [name, source] of Object.entries(files)) {
      const file = path.join(cwd, "apps/console", name);
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(file, source);
    }
    return spawnSync(process.execPath, ["--experimental-vm-modules",
      path.resolve("scripts/checks/modules.cjs")], { cwd, encoding: "utf8", timeout: 10000 });
  } finally {
    fs.rmSync(cwd, { force: true, recursive: true });
  }
}

test("links shared dependencies without evaluating the app or vendor scripts", () => {
  const result = check({
    "app.js": 'import "./shared.js"; import "./view.js"; throw Error("executed")',
    "view.js": 'import "./shared.js"',
    "shared.js": "",
    "vendor/lucide.js": "invalid javascript",
  });
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /Linked 3 console modules/);
});

test("rejects unresolved imports, layer violations, cycles and orphan modules", () => {
  for (const [files, message] of [
    [{ "app.js": 'import "external"' }, /Invalid dependency/],
    [{ "app.js": 'import ".\/missing.js"' }, /Invalid dependency/],
    [{ "app.js": 'import "./core/x.js"', "core/x.js": 'import "../features/x.js"', "features/x.js": "" }, /Feature import/],
    [{ "app.js": 'import "./x.js"', "x.js": 'import "./app.js"' }, /app.js -> x.js -> app.js/],
    [{ "app.js": "", "unused.js": "" }, /Unreachable module/],
  ]) {
    const result = check(files);
    assert.equal(result.status, 1);
    assert.match(result.stderr, message);
  }
});

test("website redirects canonicalize the host and move legacy demos to the localized homepage", () => {
  const { runInNewContext } = require("node:vm");
  const bare = "relaydesk.johannes-bauer.dev";
  const root = path.resolve("apps/website");
  const pages = fs.readdirSync(root, { recursive: true }).filter(name => name.endsWith(".html"));
  assert.ok(pages.length > 0);
  for (const page of pages) {
    const html = fs.readFileSync(path.join(root, page), "utf8");
    const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
    assert.equal(scripts.length, 1);
    for (const hostname of [bare, "www." + bare, "localhost"]) {
      const route = "/" + page.split(path.sep).join("/").replace(/index.html$/, "") + "?lang=test#intro";
      const href = "https://" + hostname + route;
      const calls = [];
      runInNewContext(scripts[0][1], { URL, location: { hostname, href, replace: url => calls.push(url) } },
        { filename: path.join(root, page), timeout: 1000 });
      const canonical = hostname === bare ? "www." + bare : hostname;
      if (route.startsWith("/demo/") || route.startsWith("/en/demo/")) {
        const home = route.startsWith("/en/") ? "/en/" : "/";
        assert.deepEqual(calls, ["https://" + canonical + home + "?lang=test#workflow"]);
      } else {
        assert.deepEqual(calls, hostname === bare ? ["https://www." + bare + route] : []);
      }
    }
  }
});
