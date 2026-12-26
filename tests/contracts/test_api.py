"""Regenerate reviewed snapshots with make contracts."""

import json
import unittest
from pathlib import Path

from fastapi.routing import iter_route_contexts

from server.main import app

ROOT = Path("/app/contracts")


def snapshots():
    # FastAPI resolves duplicate class names using module paths and import
    # order. Keep the two Poll schema references stable across file moves.
    api = json.loads(json.dumps(app.openapi()))
    schemas = api["components"]["schemas"]
    polls = {}
    for action, name in (("claim", "Poll"), ("host", "server__power__Poll")):
        endpoint = api["paths"][f"/api/agent/{action}"]["post"]
        ref = endpoint["requestBody"]["content"]["application/json"]["schema"]
        polls[name] = schemas.pop(ref["$ref"].split("/")[-1])
        ref["$ref"] = f"#/components/schemas/{name}"
    schemas.update(polls)
    yield ROOT / "api/openapi.json", api
    for action in ("claim", "heartbeat", "step", "pause", "continuation", "finish", "action", "verify"):
        yield (
            ROOT / f"agent/{action}.schema.json",
            app_model(action).model_json_schema(),
        )


def app_model(action):
    route = next(
        r
        for r in iter_route_contexts(app.routes)
        if r.path == f"/api/agent/{action}" and "POST" in r.methods
    )
    return route.body_field.field_info.annotation


class ContractTests(unittest.TestCase):
    def test_wire_contracts(self):
        for path, data in snapshots():
            with self.subTest(path=path):
                self.assertEqual(
                    path.read_text(), json.dumps(data, sort_keys=True, indent=2) + "\n"
                )

    def test_examples(self):
        for name in ("claim", "finish"):
            app_model(name).model_validate_json(
                (ROOT / f"examples/{name}.json").read_text()
            )


if __name__ == "__main__":
    for path, data in snapshots():
        path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


class ActionContract(unittest.TestCase):
    def test_allowed_actions(self):
        from server.integrations.openai.actions import _allowed

        for expected, action, *modifier in json.loads((ROOT / "examples/actions.json").read_text()):
            with self.subTest(action=action):
                self.assertEqual(_allowed(action, 20, 20, *modifier), expected)
