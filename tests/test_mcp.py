import io
import json
import subprocess
import sys
import unittest

from tests.helpers import BridgeFixture
from tests.test_diagnose import free_port
from zebra_print_bridge.control import Control
from zebra_print_bridge.mcp_server import PROTOCOL_VERSIONS, TOOLS, McpServer
from zebra_print_bridge.zpl import redact

LABEL = "^XA^CI28^FO20,20^A0N,30,30^FDJane Roe 42^FS^XZ"


class RedactTest(unittest.TestCase):
    def test_keeps_the_layout_and_hides_the_text(self):
        self.assertEqual(redact(LABEL), "^XA^CI28^FO20,20^A0N,30,30^FDXxxx Xxx 00^FS^XZ")

    def test_hides_everything_that_may_carry_content(self):
        for text in (
            "^FXJane^FS",
            "^GFA,8,8,1,4A616E65^FS",
            "~DGR:A.GRF,8,1,4A616E65",
            "^XZ Jane",
            "Jane ^XA",
            "^FO1,1 Jane Roe^FS",
            "~BYJane",
            "^KPJane",
            "^FDa~b Jane^FS",
            "^FVJañe^FS",
            "^SNJane,1,Y^FS",
            "^fdJane^fs",
            "^CC/ /XA/FDJane/FS",
        ):
            with self.subTest(text=text):
                shown = redact(text)
                self.assertNotIn("Jane", shown)
                self.assertNotIn("ñ", shown)
                self.assertNotIn("4A61", shown)


class McpTest(unittest.TestCase):
    def setUp(self):
        self.bridge = BridgeFixture()
        self.addCleanup(self.bridge.close)
        self.server = self.make()

    def make(self, port=None, **options):
        return McpServer(Control(port or self.bridge.port, config=self.bridge.server.config), **options)

    def ask(self, method, params=None, server=None):
        return (server or self.server).handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

    def tool(self, name, server=None, **arguments):
        result = self.ask("tools/call", {"name": name, "arguments": arguments}, server)["result"]
        text = result["content"][0]["text"]
        return result["isError"], text

    def send_label(self, data=LABEL):
        self.bridge.request("POST", "write", {"device": {"uid": "mock-1"}, "data": data})

    def test_handshake(self):
        result = self.ask("initialize", {"protocolVersion": "2025-06-18"})["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertIn("tools", result["capabilities"])
        newest = self.ask("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"]
        self.assertEqual(newest, PROTOCOL_VERSIONS[0])
        self.assertIsNone(self.server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(self.ask("nope")["error"]["code"], -32601)
        self.assertEqual(self.ask("tools/call", {"name": "nope"})["error"]["code"], -32602)
        self.assertEqual(self.server.handle([])["error"]["code"], -32600)

    def test_every_tool_is_implemented_and_the_ones_that_act_say_so(self):
        for tool in self.ask("tools/list")["result"]["tools"]:
            self.assertTrue(callable(getattr(self.server, "tool_" + tool["name"])))
        acting = {t["name"] for t in TOOLS if not t["annotations"]["readOnlyHint"]}
        self.assertEqual(acting, {"print_test_label", "calibrate", "resume"})

    def test_check_printer(self):
        self.bridge.printer.errors = ["media_out"]
        failed, text = self.tool("check_printer")
        result = json.loads(text)
        self.assertFalse(failed)
        self.assertEqual(result["checked"], "mock-1")
        self.assertEqual(result["checks"][0]["code"], "flag_media_out")
        self.assertTrue(self.tool("check_printer", uid="nope")[0])

    def test_label_text_is_masked_unless_allowed(self):
        self.send_label("^XA^FDJañe^FS^XZ")
        _, jobs = self.tool("list_jobs")
        job = json.loads(jobs)[0]
        _, detail = self.tool("get_job", job_id=job["id"])
        for text in (jobs, detail, self.tool("diagnose")[1]):
            self.assertNotIn("Jañe", text)
            self.assertNotIn("ñ", text)
        self.assertEqual(job["warnings"], ["not_utf8"])
        self.assertIn("Jañe", self.tool("get_job", self.make(full_zpl=True), job_id=job["id"])[1])

    def test_actions_reach_the_printer(self):
        for name, sent in (("print_test_label", b"ZPB-TEST"), ("calibrate", b"~JC"), ("resume", b"~PS")):
            self.assertFalse(self.tool(name, uid="mock-1")[0])
            self.assertTrue(self.bridge.printer.wait_for(sent), name)

    def test_bad_arguments_are_told_to_the_assistant(self):
        for name, arguments in (
            ("get_job", {}),
            ("get_job", {"job_id": "1/../../x"}),
            ("get_job", {"job_id": True}),
            ("list_jobs", {"other": 1}),
            ("get_job", {"job_id": 999}),
        ):
            self.assertTrue(self.tool(name, **arguments)[0], (name, arguments))

    def test_service_stopped(self):
        failed, text = self.tool("list_jobs", self.make(free_port()))
        self.assertTrue(failed)
        self.assertIn("zebra-print-bridge-ctl start", text)

    def test_lines_in_and_out(self):
        out = io.StringIO()
        self.server.serve(io.StringIO('not json\n\n{"jsonrpc":"2.0","id":7,"method":"ping"}\n'), out)
        answers = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([a["id"] for a in answers], [None, 7])
        self.assertEqual(answers[0]["error"]["code"], -32700)

    def test_as_a_process(self):
        command = [sys.executable, "-m", "zebra_print_bridge.control", "mcp", "--port", str(self.bridge.port)]
        messages = "".join(
            json.dumps({"jsonrpc": "2.0", "id": i, "method": method}) + "\n"
            for i, method in ((1, "initialize"), (2, "tools/list"))
        )
        done = subprocess.run(command, input=messages, capture_output=True, text=True, timeout=20)
        self.assertEqual([json.loads(line)["id"] for line in done.stdout.splitlines()], [1, 2], done.stderr)


if __name__ == "__main__":
    unittest.main()
