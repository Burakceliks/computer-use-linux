import sys
import contextlib
import io
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "adapters" / "cli"))

import computer_use_linux_cli as cli


class TestCliParser(unittest.TestCase):
    def test_build_parser_basic_commands(self):
        p = cli.build_parser()
        a1 = p.parse_args(["--json", "windows"])
        self.assertTrue(a1.json)
        self.assertEqual(a1.cmd, "windows")

        a2 = p.parse_args(["window", "win:abc", "activate"])
        self.assertEqual((a2.ref, a2.action), ("win:abc", "activate"))

        a3 = p.parse_args(["click", "10", "20", "--right", "--double"])
        self.assertTrue(a3.right and a3.double)
        self.assertEqual(a3.target, ["10", "20"])

    def test_norm_argv_and_protect_dash_text(self):
        self.assertEqual(cli._norm_argv(["windows", "--json"]), ["--json", "windows"])
        self.assertEqual(cli._norm_argv(["launch", "app", "--json"]), ["launch", "app", "--json"])

        p = cli.build_parser()
        protected = cli._protect_dash_text(p, ["term-send", "t:1", "-ls", "--key", "Enter"])
        self.assertEqual(protected, ["term-send", "--key", "Enter", "--", "t:1", "-ls"])

        plain = ["term-send", "t:1", "pwd"]
        self.assertEqual(cli._protect_dash_text(p, plain), plain)
        with_sep = ["type", "--", "-rf"]
        self.assertEqual(cli._protect_dash_text(p, with_sep), with_sep)


    def test_version_flag_outputs_package_version(self):
        from computer_use_linux import __version__
        p = cli.build_parser()
        for flag in ("-V", "--version"):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit) as cm:
                    p.parse_args([flag])
            self.assertEqual(cm.exception.code, 0)
            self.assertEqual(buf.getvalue().strip(), f"computer-use-linux {__version__}")
    def test_drag_button_and_steps_options(self):
        p = cli.build_parser()
        a_def = p.parse_args(["drag", "1", "2", "3", "4"])
        self.assertEqual((a_def.button, a_def.right, a_def.middle, a_def.steps), (None, False, False, 12))

        a_custom = p.parse_args(["drag", "1", "2", "3", "4", "--right", "--steps", "20"])
        self.assertTrue(a_custom.right)
        self.assertEqual(a_custom.steps, 20)

        a_btn = p.parse_args(["drag", "1", "2", "3", "4", "--button", "middle", "--steps", "5"])
        self.assertEqual((a_btn.button, a_btn.steps), ("middle", 5))


if __name__ == "__main__":
    unittest.main()
