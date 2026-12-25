"""Check Python boundaries without importing GUI or service dependencies."""

import ast
from graphlib import TopologicalSorter
from pathlib import Path

SHARED = {"relaydesk_client", "relaydesk_diagnostics"}
ROOTS = {"server", "agent", "host"} | SHARED
graph = {}


def dependencies(node, package):
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if node.level:
        base = package[: len(package) + 1 - node.level]
    else:
        base = ()
    prefix = ".".join((*base, node.module or "")).strip(".")
    return [
        *([prefix] if node.module else []),
        *(f"{prefix}.{a.name}" for a in node.names),
    ]


for root in sorted(ROOTS):
    source = Path("packages") if root in SHARED else Path("apps") / root
    if not (source / root / "__init__.py").is_file():
        raise SystemExit(f"Missing package: {root}")
    for path in (source / root).rglob("*.py"):
        if path.name.startswith("test_"):
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        relative = path.relative_to(source)
        module = ".".join(relative.with_suffix("").parts).removesuffix(".__init__")
        graph[module] = set()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            for name in dependencies(node, relative.parent.parts):
                target = name.split(".")[0]
                if target not in ROOTS:
                    continue
                if target not in {root, "relaydesk_diagnostics"} and not (
                    root in {"agent", "host"} and target == "relaydesk_client"
                ):
                    raise SystemExit(f"{path}:{node.lineno} cannot import {name}")
                if path.stem in {"repository", "service", "schemas"} and name.endswith(
                    ".routes"
                ):
                    raise SystemExit(f"{path}:{node.lineno} imports HTTP routes")
                if node in tree.body and name != module:
                    graph[module].add(name)
        if path.stem == "routes" and path.parent.name in {
            "agents",
            "runs",
            "skills",
            "workflows",
            "workspaces",
            "webhooks",
        }:
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in {
                    "execute",
                    "connection",
                }:
                    raise SystemExit(
                        f"{path}:{node.lineno} accesses the database directly"
                    )

# Ignore deferred imports for driver selection and optional GUI dependencies.
order = TopologicalSorter({k: v.intersection(graph) for k, v in graph.items()})
list(order.static_order())
print(f"Checked {len(graph)} Python modules")
