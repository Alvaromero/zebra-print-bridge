import tempfile
import unittest
from pathlib import Path

from tests.helpers import BridgeFixture
from tests.test_diagnose import free_port, make_device
from zebra_print_bridge import troubleshoot
from zebra_print_bridge.devices import PrinterInfo

LABEL = "^XA^FO20,20^FDJane Roe^FS^XZ"


def by_code(result) -> dict:
    return {check["code"]: check for check in result["checks"]}


class UsbChecksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sysfs, self.dev = Path(tmp.name, "sys"), Path(tmp.name, "dev")

    def codes(self, enabled=True):
        checks = troubleshoot.usb_checks({"usb": {"enabled": enabled}}, str(self.sysfs), str(self.dev))
        return [c["code"] for c in checks if c["code"] != "cups_queue"]  # depends on this machine's CUPS

    def test_working_printer_has_nothing_to_report(self):
        make_device(self.sysfs, self.dev, "1-2")
        self.assertEqual(self.codes(), [])
        self.assertEqual(self.codes(enabled=False), ["usb_off"])

    def test_driver_problems(self):
        make_device(self.sysfs, self.dev, "1-2", driver="usbfs")
        make_device(self.sysfs, self.dev, "1-3", driver=None)
        self.assertEqual(self.codes(), ["usb_taken", "usb_no_driver"])

    def test_missing_device_node(self):
        make_device(self.sysfs, self.dev, "1-2")
        (self.dev / "usb" / "lp0").unlink()
        self.assertEqual(self.codes(), ["usb_no_access"])


class PrinterChecksTest(unittest.TestCase):
    def codes(self, status, connection="usb"):
        info = PrinterInfo(uid="u", name="P", connection=connection, key=(), make_transport=None)
        return [c["code"] for c in troubleshoot.printer_checks(info, False, status)]

    def test_states(self):
        self.assertEqual(self.codes({"state": "offline", "error": "x"}), ["offline"])
        self.assertEqual(self.codes({"state": "offline", "error": "x"}, "network"), ["offline_network"])
        self.assertEqual(self.codes({"state": "no_response"}), ["no_response"])
        self.assertEqual(self.codes({"state": "unsupported"}), ["print_only"])

    def test_every_flag_is_reported(self):
        status = {
            "state": "error",
            "errors": ["head_open", "media_out", "cutter_fault"],
            "warnings": ["need_calibrate", "clean_printhead"],
        }
        self.assertEqual(
            self.codes(status),
            ["flag_media_out", "flag_head_open", "flag_other", "flag_need_calibrate", "flag_warning"],
        )


class TroubleshootTest(unittest.TestCase):
    def setUp(self):
        self.bridge = BridgeFixture(virtual_printers=True)
        self.addCleanup(self.bridge.close)

    def run_checks(self, uid=""):
        status, result = self.bridge.ui("ui/api/troubleshoot", {"uid": uid})
        self.assertEqual(status, 200)
        return result

    def write(self, uid, data=LABEL):
        self.bridge.request("POST", "write", {"device": {"uid": uid}, "data": data})

    def test_ready_printer_without_labels(self):
        result = self.run_checks()
        self.assertEqual(result["uid"], "mock-1")  # the default one
        checks = by_code(result)
        self.assertEqual(checks["ready"]["level"], "ok")
        self.assertIn("no_labels", checks)
        self.assertFalse([c for c in result["checks"] if c["level"] == "error"])

    def test_worst_first_with_the_fix(self):
        self.bridge.printer.errors = ["paused"]
        first = self.run_checks()["checks"][0]
        self.assertEqual((first["code"], first["level"], first["actions"]), ("flag_paused", "error", ["resume"]))

    def test_label_sent_to_another_printer(self):
        self.write("virtual:zd421-203")
        checks = by_code(self.run_checks("mock-1"))
        self.assertEqual(checks["other_printer"]["params"]["other"], "Virtual ZD421-203dpi")
        self.assertIn("virtual", by_code(self.run_checks("virtual:zd421-203")))

    def test_last_label(self):
        self.write("mock-1", "^XA^FDñ^FS^XZ")
        checks = by_code(self.run_checks("mock-1"))
        self.assertIn("last_sent", checks)
        self.assertIn("encoding", checks)

    def test_unknown_printer_falls_back_to_the_default(self):
        self.assertEqual(self.run_checks("gone")["uid"], "mock-1")

    def test_website_waiting_for_approval(self):
        self.bridge.request("GET", "available", origin="https://new.example")
        check = by_code(self.run_checks())["origin_pending"]
        self.assertEqual((check["params"]["origin"], check["actions"]), ("https://new.example", ["allow_origin"]))

    def test_only_known_commands(self):
        status, _ = self.bridge.ui("ui/api/printers/command", {"uid": "mock-1", "command": "calibrate"})
        self.assertEqual(status, 200)
        self.assertTrue(self.bridge.printer.wait_for(b"~JC"))
        for body in ({"uid": "mock-1", "command": "^XA^XZ"}, {"uid": "mock-1"}, {"command": "resume"}):
            self.assertEqual(self.bridge.ui("ui/api/printers/command", body)[0], 400, body)

    def test_virtual_printer_resumes(self):
        uid = "virtual:zd421-203"
        self.bridge.ui("ui/api/virtual/update", {"uid": uid, "errors": ["paused", "media_out"]})
        self.bridge.ui("ui/api/printers/command", {"uid": uid, "command": "resume"})
        checks = by_code(self.run_checks(uid))
        self.assertNotIn("flag_paused", checks)
        self.assertIn("flag_media_out", checks)

    def test_report_has_no_label_content(self):
        self.write("mock-1")
        status, _, text = self.bridge.request("GET", "ui/api/report", origin=None)
        self.assertEqual(status, 200)
        self.assertIn("answers through the service", text)
        self.assertIn("label, ", text)
        self.assertNotIn("Jane", text)


class NoRealPrinterTest(unittest.TestCase):
    def test_only_virtual_and_unreachable(self):
        bridge = BridgeFixture(virtual_printers=True, network_printers=[])
        self.addCleanup(bridge.close)
        self.assertIn("no_real_printer", by_code(bridge.ui("ui/api/troubleshoot", {})[1]))

    def test_no_printer_at_all(self):
        bridge = BridgeFixture(network_printers=[])
        self.addCleanup(bridge.close)
        result = bridge.ui("ui/api/troubleshoot", {})[1]
        self.assertIsNone(result["uid"])
        self.assertIn("no_real_printer", by_code(result))

    def test_network_printer_off(self):
        bridge = BridgeFixture(network_printers=[{"host": "127.0.0.1", "port": free_port(), "uid": "off"}])
        self.addCleanup(bridge.close)
        self.assertEqual(bridge.ui("ui/api/troubleshoot", {})[1]["checks"][0]["code"], "offline_network")


if __name__ == "__main__":
    unittest.main()
