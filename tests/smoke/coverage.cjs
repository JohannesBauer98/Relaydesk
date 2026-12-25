const fs = require("node:fs");
const path = require("node:path");

// V8 reports nested ranges. A skipped inner block overrides a hit on its
// enclosing function on this page, but cannot undo hits on earlier pages.
function mergeScript(hits, functions) {
  const local = new Uint8Array(hits.length);
  const ranges = functions.flatMap((fn) => fn.ranges);
  ranges.sort((a, b) => a.startOffset - b.startOffset || b.endOffset - a.endOffset);
  for (const { startOffset, endOffset, count } of ranges) {
    local.fill(Number(count > 0), startOffset, endOffset);
  }
  for (let i = 0; i < hits.length; i++) hits[i] |= local[i];
}

function measure(chrome) {
  const root = path.resolve(__dirname, "../../apps/console");
  const files = new Map();
  for (const name of fs.readdirSync(root, { recursive: true })) {
    const key = name.split(path.sep).join("/");
    if (key.startsWith("vendor/") || !/\.(js|css)$/.test(key)) continue;
    const source = fs.readFileSync(path.join(root, name), "utf8");
    files.set(key, new Uint8Array(source.length));
  }

  const pending = new Set();
  return {
    async newPage(options) {
      const page = await chrome.newPage(options);
      const start = async () => {
        await page.coverage.startJSCoverage({ resetOnNavigation: false });
        await page.coverage.startCSSCoverage({ resetOnNavigation: false });
      };
      await start();
      pending.add(page);
      const collect = async () => {
        const js = await page.coverage.stopJSCoverage();
        const css = await page.coverage.stopCSSCoverage();
        for (const entry of [...js, ...css]) {
          if (!entry.url) continue;
          const hits = files.get(new URL(entry.url).pathname.slice(1));
          if (!hits) continue;
          if (entry.functions) mergeScript(hits, entry.functions);
          else for (const { start, end } of entry.ranges) hits.fill(1, start, end);
        }
      };
      // Chrome may discard the old execution context during full navigation.
      page.checkpointCoverage = async () => {
        await collect();
        await start();
      };
      const reload = page.reload.bind(page);
      page.reload = async (...args) => {
        await page.checkpointCoverage();
        return reload(...args);
      };
      const close = page.close.bind(page);
      page.close = async (...args) => {
        if (pending.delete(page)) await collect();
        return close(...args);
      };
      return page;
    },
    async report() {
      for (const page of pending) await page.close();
      for (const ext of [".js", ".css"]) {
        let total = 0, used = 0, count = 0;
        for (const [name, hits] of files) {
          if (!name.endsWith(ext)) continue;
          count++;
          total += hits.length;
          const covered = hits.reduce((sum, hit) => sum + hit, 0);
          used += covered;
          if (covered < hits.length) {
            const source = fs.readFileSync(path.join(root, name), "utf8");
            const missed = [];
            let offset = 0;
            source.split("\n").forEach((line, index) => {
              if (line.split("").some((ch, i) => ch.trim() && !hits[offset + i])) missed.push(index + 1);
              offset += line.length + 1;
            });
            console.log(`Uncovered ranges ${name} lines ${missed.join(",")}`);
          }
          console.log(`Coverage file apps/console/${name} ${covered}/${hits.length}`);
        }
        console.log(`Console coverage ${ext} (${count} files) ${used}/${total} UTF-16 units (${(100 * used / total).toFixed(2)}%)`);
      }
    },
  };
}

module.exports = { measure, mergeScript };
