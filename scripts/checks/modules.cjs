// Parse and link without evaluating DOM code or loading remote resources.
const { readFileSync, readdirSync } = require("node:fs");
const path = require("node:path");
const { SourceTextModule } = require("node:vm");
const root = path.resolve("apps/console");
const modules = new Map();
for (const file of readdirSync(root, {recursive: true})) {
  if (!file.endsWith(".js") || file === path.join("vendor", "lucide.js")) continue;
  const source = readFileSync(path.join(root, file), "utf8");
  modules.set(file, new SourceTextModule(source, {identifier: file}));
}

function resolve(specifier, parent) {
  const name = path.join(path.dirname(parent.identifier), specifier);
  if (!specifier.startsWith(".") || !modules.has(name))
    throw Error(`Invalid dependency: ${parent.identifier} -> ${specifier}`);
  if (/^(components|core)\//.test(parent.identifier) && name.startsWith("features/"))
    throw Error(`Feature import in ${parent.identifier}`);
  return modules.get(name);
}

const visited = new Set();
function check(module, ancestors) {
  const name = module.identifier;
  if (ancestors.includes(name)) throw Error([...ancestors, name].join(" -> "));
  if (visited.has(name)) return;
  visited.add(name);
  for (const specifier of module.dependencySpecifiers)
    check(resolve(specifier, module), [...ancestors, name]);
}
const app = modules.get("app.js");
check(app, []);
for (const file of modules.keys())
  if (!visited.has(file)) throw Error(`Unreachable module: ${file}`);
app.link(resolve).then(() => console.log(`Linked ${modules.size} console modules`));
