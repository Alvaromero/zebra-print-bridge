import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.helpers import BridgeFixture
from zebra_print_bridge.assistant import ACTION_LIMITS, MAX_CALLS, SYSTEM_PROMPT, _functions
from zebra_print_bridge.config import DEFAULTS, check

KEY = "sk-or-test-123"


def says(text):
    return {"role": "assistant", "content": text}


def calls(*tools):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
            for i, (name, arguments) in enumerate(tools)
        ],
    }


class FakeAi(ThreadingHTTPServer):
    """An OpenAI-compatible service that answers what the test wrote, in order (the last one repeats)."""

    def __init__(self, *answers):
        self.answers, self.requests, self.release = list(answers), [], threading.Event()
        self.release.set()
        super().__init__(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server_address[1]}/v1"

    def close(self):
        self.release.set()
        self.shutdown()
        self.server_close()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        ai = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ai.requests.append((self.path, dict(self.headers), body))
        ai.release.wait(10)
        answer = ai.answers.pop(0) if len(ai.answers) > 1 else ai.answers[0]
        status, payload = answer if isinstance(answer, tuple) else (200, {"choices": [{"message": answer}]})
        data = json.dumps(payload).encode()
        self.send_response(status)
        if status == 302:
            self.send_header("Location", ai.url + "/elsewhere")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class AssistantTest(unittest.TestCase):
    def setup_bridge(self, *answers, key=KEY):
        self.ai = FakeAi(*answers)
        self.addCleanup(self.ai.close)
        self.bridge = BridgeFixture(assistant={"base_url": self.ai.url, "api_key": key, "model": "test/model"})
        self.addCleanup(self.bridge.close)

    def start(self, **body):
        return self.bridge.ui("ui/api/assistant/start", {"uid": "mock-1", "language": "es", **body})

    def wait(self, *statuses):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            view = self.bridge.ui("ui/api/assistant")[1]
            if view["status"] in statuses:
                return view
            time.sleep(0.05)
        self.fail(f"still {view['status']}: {view['events']}")

    def results(self):
        return [m["content"] for m in self.ai.requests[-1][2]["messages"] if m["role"] == "tool"]

    def test_finds_fixes_and_concludes(self):
        self.setup_bridge(calls(("check_printer", {})), calls(("resume", {})), says("**Listo.**"))
        self.bridge.printer.errors = ["paused"]
        self.assertEqual(self.start(problem="No sale nada")[0], 200)
        view = self.wait("done")
        self.assertEqual(
            [e.get("name", e["type"]) for e in view["events"]], ["person", "check_printer", "resume", "text"]
        )
        self.assertEqual(view["events"][-1]["text"], "Listo.")
        self.assertTrue(self.bridge.printer.wait_for(b"~PS"))
        path, headers, body = self.ai.requests[0]
        self.assertEqual(
            (path, headers["Authorization"], body["model"]), ("/v1/chat/completions", f"Bearer {KEY}", "test/model")
        )
        self.assertIn("write in Spanish", body["messages"][0]["content"])
        self.assertIn("No sale nada", body["messages"][1]["content"])
        self.assertIn("flag_paused", self.results()[0])

    def test_question_and_answer(self):
        ask = calls(
            ("check_printer", {}), ("ask_person", {"question": "¿Qué salió?", "options": ["Nada", "En blanco"]})
        )
        self.setup_bridge(ask, says("Gracias"))
        self.start()
        question = self.wait("asking")["events"][-1]
        self.assertEqual((question["text"], question["options"]), ("¿Qué salió?", ["Nada", "En blanco"]))
        self.bridge.ui("ui/api/assistant/answer", {"text": "Nada"})
        self.wait("done")
        messages = self.ai.requests[-1][2]["messages"]
        asked = {c["id"] for m in messages for c in m.get("tool_calls", [])}
        self.assertEqual({m["tool_call_id"] for m in messages if m["role"] == "tool"}, asked)  # every call answered
        self.assertIn("Nada", messages[-1]["content"])
        self.bridge.ui("ui/api/assistant/answer", {"text": "Sigue igual"})  # it goes on after the conclusion
        self.wait("done")
        self.assertEqual(self.ai.requests[-1][2]["messages"][-1], {"role": "user", "content": "Sigue igual"})

    def test_limits_do_not_depend_on_the_prompt(self):
        greedy = [calls(("print_test_label", {"uid": "other"}))] * 4
        self.setup_bridge(
            *greedy, calls(("calibrate", {}), ("calibrate", {})), calls(("approve_website", {})), says("ok")
        )
        self.start()
        self.wait("done")
        results = self.results()
        self.assertEqual(
            sum("job_id" in r for r in results), ACTION_LIMITS["print_test_label"] + ACTION_LIMITS["calibrate"]
        )
        self.assertEqual(sum("maximum" in r for r in results), 3)
        self.assertIn("no tool", results[-1])
        jobs = self.bridge.ui("ui/api/state")[1]["jobs"]
        self.assertEqual({j["uid"] for j in jobs}, {"mock-1"})  # not the printer the model asked for

    def test_never_ends_by_itself(self):
        self.setup_bridge(calls(("list_jobs", {})))
        self.start()
        self.assertEqual(self.wait("error")["events"][-1]["code"], "limit")
        self.assertEqual(len(self.ai.requests), MAX_CALLS)

    def test_what_is_sent_has_no_label_text_nor_user_name(self):
        self.bridge_label = "^XA^FDJane Roe^FS^XZ"
        self.setup_bridge(calls(("get_job", {"job_id": 1}), ("list_jobs", {}), ("diagnose", {})), says("ok"))
        self.bridge.request("POST", "write", {"device": {"uid": "mock-1"}, "data": self.bridge_label})
        self.start()
        self.wait("done")
        sent = json.dumps(self.ai.requests[-1][2]["messages"])
        self.assertIn("Xxxx Xxx", sent)
        self.assertNotIn("Jane", sent)
        self.assertNotIn(KEY, sent)
        user = os.environ.get("USER", "")
        if len(user) > 2:
            self.assertNotRegex(sent, rf"\b{user}\b")

    def test_service_errors(self):
        for answer, code in (
            ((401, {"error": {"message": "No auth"}}), "key"),
            ((402, {"error": {"message": "Credits"}}), "credit"),
            ((429, {}), "busy"),
            ((302, {}), "service"),  # a redirect would carry the key somewhere else
            ((200, {"error": {"message": "provider down"}}), "service"),
            (calls(("check_printer", {}))["tool_calls"][0] and (200, {"choices": []}), "service"),
        ):
            with self.subTest(answer=answer):
                self.setup_bridge(answer)
                self.start()
                self.assertEqual(self.wait("error")["events"][-1]["code"], code)
                self.assertEqual(len(self.ai.requests), 1)

    def test_malformed_calls_are_answered(self):
        bad = calls(("get_job", {}))
        bad["tool_calls"][0]["function"]["arguments"] = "{not json"
        self.setup_bridge(bad, calls(("ask_person", {})), says("ok"))
        self.start()
        self.wait("done")
        self.assertEqual(len(self.results()), 2)

    def test_stop(self):
        self.setup_bridge(calls(("print_test_label", {})))
        self.ai.release.clear()
        self.start()
        self.assertEqual(self.start()[0], 409)  # one at a time
        self.assertEqual(self.bridge.ui("ui/api/assistant/stop", {})[1]["status"], "stopped")
        self.ai.release.set()
        time.sleep(0.5)
        self.assertEqual(self.bridge.ui("ui/api/state")[1]["jobs"], [])
        self.assertEqual(self.bridge.ui("ui/api/assistant/answer", {"text": "x"})[0], 409)

    def test_unknown_printer(self):
        self.setup_bridge(says("ok"))
        self.assertEqual(self.start(uid="nope")[0], 404)


class AssistantSettingsTest(unittest.TestCase):
    def setUp(self):
        self.bridge = BridgeFixture()
        self.addCleanup(self.bridge.close)

    def save(self, **body):
        return self.bridge.ui("ui/api/settings/assistant", body)

    def test_key_from_the_viewer(self):
        self.assertFalse(self.bridge.ui("ui/api/assistant")[1]["configured"])
        self.assertEqual(self.bridge.ui("ui/api/assistant/start", {"uid": "mock-1"})[0], 409)
        status, settings = self.save(api_key=KEY, model="other/model")
        self.assertEqual(status, 200)
        self.assertEqual((settings["assistant"]["key"], settings["assistant"]["model"]), ("user", "other/model"))
        self.assertTrue(settings["assistant"]["configured"])
        path = self.bridge.server.registry.settings.path
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn(KEY, path.read_text())
        for page in ("ui/api/settings", "ui/api/state", "ui/api/assistant"):
            self.assertNotIn(KEY, json.dumps(self.bridge.ui(page)[1]))
        self.assertNotIn(KEY, self.bridge.request("GET", "ui/api/report", origin=None)[2])
        self.save(model="")  # back to the default model, the key stays
        settings = self.save(api_key="")[1]["assistant"]
        self.assertEqual((settings["key"], settings["model"]), (None, DEFAULTS["assistant"]["model"]))

    def test_invalid_values(self):
        for body in ({"api_key": "a b"}, {"api_key": "a\nX-Header: 1"}, {"model": "a b"}, {"model": "../<x>"}):
            self.assertEqual(self.save(**body)[0], 400, body)

    def test_config(self):
        def errors(value):
            return check({**DEFAULTS, "assistant": value})[0]

        self.assertEqual(errors({"base_url": "http://127.0.0.1:11434/v1", "model": "local"}), [])
        self.assertEqual(errors({"base_url": None}), [])
        for bad in (
            {"base_url": "http://ai.example/v1"},
            {"base_url": "file:///x"},
            {"api_key": 5},
            {"api_key": "a\nb"},
        ):
            self.assertEqual(len(errors(bad)), 1, bad)
        self.assertNotIn(KEY, str(errors(KEY)))

    def test_can_be_removed(self):
        bridge = BridgeFixture(assistant={"base_url": None, "api_key": KEY})
        self.addCleanup(bridge.close)
        view = bridge.ui("ui/api/assistant")[1]
        self.assertEqual((view["enabled"], view["configured"]), (False, False))


class PromptTest(unittest.TestCase):
    def test_actions_take_no_printer(self):
        functions = {f["function"]["name"]: f["function"]["parameters"] for f in _functions()}
        for name in ACTION_LIMITS:
            self.assertEqual(functions[name]["properties"], {})
        self.assertIn("{language}", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
