import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zebra_print_bridge.distro import PACKAGES, install_command

ROOT = Path(__file__).resolve().parent.parent
PACMAN_SCRIPT = ROOT / "packaging/arch/zebra-print-bridge.install"


class StageTest(unittest.TestCase):
    def test_every_program_file_is_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([ROOT / "tools/stage.sh", tmp], check=True)
            installed = Path(tmp, "opt/zebra-print-bridge/zebra_print_bridge")
            source = ROOT / "zebra_print_bridge"
            wanted = {p.relative_to(source) for p in source.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
            self.assertEqual({p.relative_to(installed) for p in installed.rglob("*") if p.is_file()}, wanted)
            for name in ("zebra-print-bridge", "zebra-print-bridge-ctl", "zebra-print-bridge-tray"):
                self.assertEqual(Path(tmp, "usr/bin", name).stat().st_mode & 0o777, 0o755)
            self.assertTrue(Path(tmp, "usr/lib/udev/rules.d/70-zebra-print-bridge.rules").is_file())


class PacmanScriptTest(unittest.TestCase):
    """The functions pacman runs as root, with fake system commands that record what they are asked."""

    def run_function(self, name):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "log")
            for command in ("systemctl", "udevadm", "modprobe", "pkill"):
                Path(tmp, command).write_text(f'#!/bin/sh\necho "{command} $*" >> {log}\nexit 1\n')
            Path(tmp, "loginctl").write_text('#!/bin/sh\necho "0 root"; echo "1000 alice"; echo "123 gdm"\n')
            for stub in Path(tmp).iterdir():
                stub.chmod(0o755)
            script = f'set -e; export PATH={tmp}:$PATH; . "{PACMAN_SCRIPT}"; {name}'
            subprocess.run(["bash", "-c", script], check=True, capture_output=True)  # no failure stops it
            return log.read_text()

    def test_install_starts_it_only_for_people_logged_in(self):
        log = self.run_function("post_install")
        self.assertIn("systemctl --user -M alice@ enable --now zebra-print-bridge.service", log)
        self.assertIn("modprobe usblp", log)
        self.assertNotIn("root@", log)
        self.assertNotIn("gdm@", log)

    def test_upgrade_respects_what_each_user_chose(self):
        log = self.run_function("post_upgrade")
        self.assertIn("try-restart zebra-print-bridge.service", log)
        self.assertNotRegex(log, r"\b(enable|start)\b ")

    def test_remove_stops_it(self):
        self.assertIn("disable --now zebra-print-bridge.service", self.run_function("pre_remove"))


class DistroTest(unittest.TestCase):
    def command(self, *tools):
        with mock.patch.object(shutil, "which", lambda name: name if name in tools else None):
            return install_command("pillow")

    def test_command_of_each_distribution(self):
        self.assertEqual(self.command("pacman"), "sudo pacman -S python-pillow")
        self.assertEqual(self.command("apt"), "sudo apt install python3-pil")
        self.assertEqual(self.command("apt", "pacman"), "sudo apt install python3-pil")

    def test_the_package_offers_what_the_messages_name(self):
        text = (ROOT / "packaging/arch/PKGBUILD").read_text()
        offered = set(re.findall(r'"([\w-]+): ', text))
        for _, arch in PACKAGES.values():
            self.assertLessEqual(set(arch.split()), offered)


if __name__ == "__main__":
    unittest.main()
