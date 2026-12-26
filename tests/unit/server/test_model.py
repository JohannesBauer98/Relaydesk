"""Offline Responses adapter tests. No OpenAI credentials or outbound traffic."""

import base64
import json
import struct
import unittest
import zlib
from unittest.mock import patch

import httpx

from server.integrations.openai import model, client


def png(width=20, height=10):
    def chunk(name, data):
        block = name + data
        return (
            struct.pack(">I", len(data)) + block + struct.pack(">I", zlib.crc32(block))
        )

    buf = b"\x89PNG\r\n\x1a\n" + chunk(
        b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    )
    buf += chunk(b"IDAT", zlib.compress(bytes((width + 1) * height))) + chunk(
        b"IEND", b""
    )
    return base64.b64encode(buf).decode()


def response(*items, status="completed", code=200):
    return httpx.Response(
        code,
        json={"status": status, "output": items},
        request=httpx.Request("POST", "https://example.org"),
    )


def call(*actions):
    return {
        "type": "computer_call",
        "status": "completed",
        "call_id": "call_02",
        "actions": actions,
    }


def message(text):
    return {
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text}],
    }


CLICK = {"type": "click", "button": "left", "x": 19, "y": 9}


class TestModel(unittest.TestCase):
    def setUp(self):
        mocked = patch.object(client.httpx, "post")
        self.post = mocked.start()
        self.addCleanup(mocked.stop)
        self.args = {
            "api_key": "fixture-test-key",
            "model": "fixture-model",
            "instructions": "Search",
            "user_input": "case #7",
            "image": png(),
            "feedback": "test screen",
            "history": [],
        }

    def test_application_shortcuts_require_matching_worker(self):
        for modifier, alias in [("cmd", "Command"), ("ctrl", "Control")]:
            for key in "LNWARFZ":
                action = {"type": "keypress", "keys": [alias, key]}
                self.post.return_value = response(call(action))
                decision, _ = model.step(
                    **self.args, multi_app=True, shortcut_modifier=modifier
                )
                self.assertEqual(decision["actions"], [action])
                with self.assertRaises(model.ModelError):
                    model.step(**self.args, multi_app=True)
        for keys in [["cmd", "q"], ["ctrl", "l"], ["cmd", "shift", "n"], [None, "l"]]:
            self.post.return_value = response(call({"type": "keypress", "keys": keys}))
            with self.assertRaises(model.ModelError):
                model.step(**self.args, multi_app=True, shortcut_modifier="cmd")

    def test_approval_disallows_preparation_cleanup_and_resumes_with_a_fresh_image(self):
        args = dict(self.args, multi_app=True, shortcut_modifier="ctrl", window_owned=True, can_close_window=True)
        for reply in [message("RESULT: [close-window] Title"), call({"type": "keypress", "keys": ["ctrl", "W"]})]:
            self.post.return_value = response(reply)
            with self.assertRaises(model.ModelError) as error:
                model.step(**args, preparing=True)
            self.assertEqual(error.exception.code, "WINDOW_NOT_VERIFIED")
        self.post.return_value = response(call(CLICK))
        args.update(history=[{"actions": []}], preparation="Example Domain", can_close_window=False)
        model.step(**args)
        payload = self.post.call_args.kwargs["json"]
        self.assertIn("Continue in the same window", payload["instructions"])
        self.assertNotIn("create a new window", payload["instructions"])
        self.assertEqual(len(payload["input"]), 1)
        context = json.loads(payload["input"][0]["content"][0]["text"])
        self.assertEqual(context["preparation_result"], "Example Domain")
        self.assertEqual(context["decision_number"], 2)
        self.assertEqual(context["recent_requests"], [])

    def test_approved_decisions_exclude_actions_before_the_pause(self):
        self.post.return_value = response(call(CLICK))
        before = {"type": "keypress", "keys": ["Enter"]}
        after = {"type": "type", "text": "[redacted]"}
        history = [{"actions": batch} for batch in ([before], [], [CLICK], [after])]
        args = dict(self.args, history=history, preparation="Example Domain", multi_app=True)
        _, records = model.step(**args)
        payload = self.post.call_args.kwargs["json"]
        context = json.loads(payload["input"][0]["content"][0]["text"])
        self.assertEqual(context["recent_requests"], [[CLICK], [after]])
        self.assertEqual(context["decision_number"], 5)
        self.assertEqual(records[:-1], history)

    def test_preparation_ownership_uses_the_current_observation_only(self):
        self.post.return_value = response(call(CLICK))
        history = [{"actions": [{"type": "keypress", "keys": ["ctrl", "n"]}]}]
        args = dict(self.args, preparing=True, multi_app=True, history=history)
        for owned, modifier in ((True, "ctrl"), (False, "ctrl"), (None, "cmd"), (True, None)):
            with self.subTest(owned=owned, modifier=modifier):
                model.step(**args, shortcut_modifier=modifier, window_owned=owned)
                instructions = self.post.call_args.kwargs["json"]["instructions"]
                self.assertEqual("The agent verified that this run opened" in instructions,
                                 bool(owned and modifier))
                self.assertIn("Never close it", instructions)
                self.assertNotIn("[close-window]", instructions)
                self.assertNotIn("W may only close", instructions)

    def test_preparation_can_reselect_the_launcher_after_losing_focus(self):
        self.post.return_value = response(call(CLICK))
        args = dict(self.args, preparing=True, multi_app=True, history=[{"actions": [CLICK]}],
                    feedback="Focus changed. Reselect an approved app from the launcher.")
        model.step(**args)
        instructions = self.post.call_args.kwargs["json"]["instructions"]
        self.assertIn("reselect that app", instructions)
        self.assertIn("No shortcuts available", instructions)
        self.assertNotIn("The agent verified", instructions)

    def test_close_only_with_verified_window_and_result(self):
        self.post.return_value = response(message("RESULT: [close-window] sample"))
        args = dict(self.args, multi_app=True, shortcut_modifier="cmd")
        with self.assertRaises(model.ModelError):
            model.step(**args)
        decision, history = model.step(**args, can_close_window=True)
        self.assertEqual(decision["result"], "sample")
        self.assertTrue(decision["close_window"])
        self.assertEqual(history[-1]["actions"][0]["keys"], ["cmd", "w"])

    def test_skipped_cleanup_uses_fresh_screen_without_fake_call(self):
        self.post.return_value = response(message("RESULT: [close-window] sample"))
        args = dict(self.args, desktop_platform="linux", shortcut_modifier="ctrl")
        _, history = model.step(**args, can_close_window=True)
        args.update(history=history, feedback="Focus changed. Action skipped.")
        self.post.return_value = response(call(CLICK))
        model.step(**args, trace=lambda *_: None)
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(len(payload["input"]), 1)
        self.assertEqual(payload["input"][0]["content"][-1]["type"], "input_image")
        self.assertNotIn("Browser shortcuts", payload["instructions"])

    def test_direct_screen_uses_computer_without_launcher(self):
        for platform in ("macos", "windows", "linux"):
            self.post.return_value = response(call(CLICK, CLICK))
            step, history = model.step(**self.args, desktop_platform=platform)
            request = self.post.call_args.kwargs["json"]
            self.assertIn("actual " + platform + " desktop", request["instructions"])
            self.assertNotIn("blue and green", request["instructions"])
            self.assertEqual(step["actions"], [CLICK])
            self.assertEqual(history[0]["actions"], [CLICK])

    def test_desktop_switch_requires_fresh_observation(self):
        self.post.return_value = response(call(CLICK, {"type": "type", "text": "old"}))
        step, history = model.step(**self.args, multi_app=True)
        self.assertEqual(step["actions"], [CLICK])
        self.assertEqual(history[0]["actions"], [CLICK])
        self.assertIn("launcher", self.post.call_args.kwargs["json"]["instructions"])

    def test_launcher_failure_is_specific_and_redacted(self):
        events = []
        self.post.return_value = response(message("BLOCKED: private information"))
        with self.assertRaisesRegex(model.ModelError, "No app selected") as error:
            model.step(**self.args, multi_app=True, trace=lambda *e: events.append(e))
        self.assertNotIn("private information", str(error.exception))
        self.assertNotIn("private information", str(events))
        self.assertEqual(events[-1][1]["reason"], str(error.exception))
        for desktop, history in [(False, []), (True, [call(CLICK)])]:
            with self.assertRaisesRegex(model.ModelError, "Review the target app"):
                model.step(**dict(self.args, history=history), multi_app=desktop)

    def test_failure_codes_redact_model_text(self):
        private = "private-screen-data"
        parts = message("RESULT: ok")["content"] + message(private)["content"]
        for item, code in [
            (message("BLOCKED: HEADING_NOT_VISIBLE"), "HEADING_NOT_VISIBLE"),
            (message("BLOCKED: WINDOW_NOT_VERIFIED"), "WINDOW_NOT_VERIFIED"),
            (message("BLOCKED"), "MODEL_BLOCKED"),
            (message(f"BLOCKED: HEADING_NOT_VISIBLE {private}"), "MODEL_BLOCKED"),
            (message("BLOCKED: STEP_LIMIT_REACHED"), "MODEL_BLOCKED"),
            (dict(message(""), content=[]), "INVALID_RESULT"),
            (dict(message(""), content=parts), "INVALID_RESULT"),
            (message(private), "INVALID_RESULT"),
            (message("RESULT: "), "INVALID_RESULT"),
            (message("RESULT: [close-window]"), "INVALID_RESULT"),
            (message("RESULT: [close-window] " + private), "WINDOW_NOT_VERIFIED"),
            (dict(message(""), content=[{"type": "refusal", "refusal": private}]), "MODEL_REFUSED"),
            (dict(call(CLICK), pending_safety_checks=[{"id": private}]), "SAFETY_CHECK"),
            (call({"type": private}), "UNSUPPORTED_ACTION"),
        ]:
            with self.subTest(code=code):
                trace = []
                self.post.return_value = response(item)
                with self.assertRaises(model.ModelError) as error:
                    model.step(**self.args, trace=lambda *e: trace.append(e))
                self.assertEqual(error.exception.code, code)
                self.assertEqual(trace[-1][0], "failed")
                self.assertEqual(trace[-1][1]["failure_code"], code)
                self.assertEqual(trace[-1][1]["http_status"], 200)
                self.assertNotIn(private, str(trace) + str(error.exception))
                self.assertIn("HEADING_NOT_VISIBLE", self.post.call_args.kwargs["json"]["instructions"])

    def test_roundtrip(self):
        typed = {"type": "type", "text": "private-keyword"}
        self.post.side_effect = [
            response({"type": "reasoning"}, call(dict(CLICK, keys=[]), typed)),
            response(message("RESULT: Case found.")),
        ]
        first, history = model.step(**self.args)
        self.assertEqual(first, {"actions": [CLICK, typed], "result": None})
        self.assertEqual(self.args["history"], [])
        self.assertEqual(
            self.post.call_args.args[0], "https://api.openai.com/v1/responses"
        )
        kwargs = self.post.call_args.kwargs
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fixture-test-key")
        body = kwargs["json"]
        self.assertEqual(body["model"], "fixture-model")
        self.assertIs(body["store"], False)
        self.assertEqual(body["tools"], [{"type": "computer"}])
        self.assertNotIn("previous_response_id", body)
        self.assertNotIn(self.args["api_key"], json.dumps(body))
        image = body["input"][0]["content"][1]
        self.assertEqual(
            image,
            {
                "type": "input_image",
                "image_url": "data:image/png;base64," + self.args["image"],
                "detail": "original",
            },
        )
        for value in (self.args["image"], typed["text"], self.args["feedback"]):
            self.assertNotIn(value, json.dumps(history))
        final, _ = model.step(**dict(self.args, history=history, image=png(width=21)))
        self.assertEqual(final, {"actions": [], "result": "Case found."})
        second = self.post.call_args.kwargs["json"]
        self.assertNotIn(self.args["image"], json.dumps(second))
        self.assertEqual(second["input"][1]["type"], "computer_call")
        self.assertEqual(second["input"][2]["call_id"], "call_02")
        self.assertEqual(second["input"][2]["output"]["type"], "computer_screenshot")
        self.assertNotIn(typed["text"], json.dumps(second))
        self.assertIn(
            CLICK,
            json.loads(second["input"][0]["content"][0]["text"])["recent_requests"][0],
        )

    def test_consecutive_screenshots_can_lead_to_completion(self):
        screenshot = {"type": "screenshot"}
        modes = [
            {},
            {"multi_app": True, "shortcut_modifier": "cmd"},
            {"multi_app": True, "shortcut_modifier": "ctrl"},
            *({"desktop_platform": platform} for platform in ("macos", "windows", "linux")),
        ]
        for mode in modes:
            with self.subTest(mode=mode):
                self.post.side_effect = [
                    response(call(screenshot)),
                    response(dict(call(screenshot), call_id="call_03")),
                    response(message("RESULT: Ready")),
                ]
                _, history = model.step(**self.args, **mode)
                decision, history = model.step(**dict(self.args, history=history), **mode)
                self.assertEqual(decision["actions"], [screenshot])
                final, _ = model.step(**dict(self.args, history=history), **mode)
                self.assertEqual(final["result"], "Ready")
                latest = self.post.call_args.kwargs["json"]["input"][-1]
                self.assertEqual(latest["call_id"], "call_03")

    def test_allowed(self):
        actions = [
            {"type": "double_click", "x": 0, "y": 0},
            {"type": "move", "x": 10, "y": 9},
            {"type": "scroll", "x": 10, "y": 1, "scroll_x": 0, "scroll_y": -100},
            {"type": "keypress", "keys": ["ENTER"]},
            {"type": "wait"},
            {"type": "screenshot"},
        ]
        self.post.return_value = response(call(*actions))
        self.assertEqual(model.step(**self.args)[0]["actions"], actions)

    def test_whole_batch_rejected(self):
        for bad in (
            dict(CLICK, x=-1),
            dict(CLICK, y=10),
            dict(CLICK, x=True),
            dict(CLICK, x=2.3),
            dict(CLICK, button="wheel"),
            dict(CLICK, keys=["SHIFT"]),
            {"type": "type", "text": "line\n"},
            {"type": "type", "text": "x" * 1001},
            {"type": "keypress", "keys": ["control", "l"]},
            {"type": "keypress", "keys": ["meta"]},
            {"type": "drag"},
            {"type": "wait", "extra": "unknown"},
            None,
        ):
            with self.subTest(bad=bad), self.assertRaises(model.ModelError):
                self.post.return_value = response(call(CLICK, bad))
                model.step(**self.args)

    def test_refusals_and_partial_output(self):
        for reply in (
            response(call(CLICK), message("RESULT: OK")),
            response(call(CLICK), status="incomplete"),
            response(dict(call(CLICK), pending_safety_checks=[{"id": "check"}])),
            response({"type": "function_call", "status": "completed"}),
            response(call()),
            response(call(*[CLICK] * 9)),
            response(),
            response(message("BLOCKED")),
            response(message("RESULT:  ")),
            response(dict(message(""), content=[{"type": "refusal", "refusal": "no"}])),
        ):
            with self.subTest(reply=reply), self.assertRaises(model.ModelError):
                self.post.return_value = reply
                model.step(**self.args)

    def test_cost_snapshot(self):
        for inputs, cached, expected in (
            (272_000, 1000, {"input": 0.5421, "output": 0.00004}),
            (272_001, 1000, {"input": 1.084204, "output": 0.00006}),
            (11, 12, None),
            (11, True, None),
        ):
            with self.subTest(inputs=inputs, cached=cached):
                reply = response(message("RESULT: ok"))
                self.post.return_value = httpx.Response(
                    200,
                    request=reply.request,
                    json=dict(
                        reply.json(),
                        usage={
                            "input_tokens": inputs,
                            "input_tokens_details": {"cached_tokens": cached},
                            "output_tokens": 4,
                        },
                    ),
                )
                events = []
                model.step(
                    **dict(self.args, model="gpt-6.2-sol"),
                    trace=lambda phase, data: events.append(data),
                )
                self.assertNotIn("estimated_cost_usd", events[0])
                self.assertEqual(events[1].get("estimated_cost_usd"), expected)

    def test_trace_metadata_only(self):
        trace = []

        def record(phase, fields):
            trace.append((phase, fields))

        result = response(message("RESULT: private-result"))
        self.post.return_value = httpx.Response(
            200,
            request=result.request,
            json={
                **result.json(),
                "id": "resp_case",
                "usage": {
                    "input_tokens": 11,
                    "output_tokens": 4,
                    "total_tokens": 15,
                    "other": "secret",
                },
            },
        )
        model.step(**self.args, trace=record)
        self.assertNotIn("http_status", trace[0][1])
        self.assertEqual(trace[1][1]["total_tokens"], 15)
        self.assertNotIn("estimated_cost_usd", trace[1][1])
        self.assertEqual(trace[1][1]["response_id"], "resp_case")
        self.post.side_effect = httpx.ReadTimeout("secret")
        with self.assertRaises(model.ModelError):
            model.step(**self.args, trace=record)
        self.assertEqual(trace[-1][1]["failure"], "timeout")
        with self.assertRaises(model.ModelError):
            model.step(**dict(self.args, image="bad"), trace=record)
        self.assertEqual(
            [phase for phase, _ in trace],
            ["requested", "completed", "requested", "failed"],
        )
        for value in [
            "secret",
            "private-result",
            "api_key",
            "instructions",
            "user_input",
            "feedback",
            "image",
        ]:
            self.assertNotIn(self.args.get(value, value), str(trace))

    def test_reject_before_network(self):
        for change in (
            {"history": [[]] * model.MAX_STEPS},
            {"api_key": " "},
            {"image": "%"},
            {"image": "YWJj"},
            {"image": png(width=4097)},
        ):
            with self.subTest(change=change), self.assertRaises(model.ModelError):
                model.step(**dict(self.args, **change))
        self.post.assert_not_called()

    def test_redact_upstream_failure(self):
        self.post.side_effect = [
            response(message("secret"), code=429),
            httpx.ReadTimeout("secret"),
        ]
        for _ in range(2):
            with self.assertRaises(model.ModelError) as err:
                model.step(**self.args)
            self.assertNotIn("secret", str(err.exception))
