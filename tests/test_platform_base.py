import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from computer_use_linux.platforms import base


class TestPlatformBase(unittest.TestCase):
    def test_cap_and_models_to_dict(self):
        c1 = base.Cap(available=True, detail="ready", needs=["tmux"])
        self.assertEqual(c1.to_dict(), {"available": True, "detail": "ready", "needs": ["tmux"]})
        c2 = base.Cap(available=False, detail="missing")
        self.assertEqual(c2.to_dict(), {"available": False, "detail": "missing"})

        w = base.WinInfo(id="w1", title="Ed", app="kate", pid=12, x=1, y=2, w=300, h=200)
        self.assertFalse(w.active)
        self.assertFalse(w.minimized)

        t = base.Terminal(ref="konsole:1:1", title="sh", program="bash", cwd="/tmp", kind="konsole", pid=42)
        self.assertEqual(t.to_dict()["kind"], "konsole")
        self.assertTrue(issubclass(base.Unsupported, RuntimeError))
        self.assertIn("activate", base.WINDOW_ACTIONS)
        self.assertIn("left", base.BUTTONS)

    def test_dirs_respect_xdg_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = {k: os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "HOME")}
            try:
                os.environ["HOME"] = tmp
                os.environ["XDG_RUNTIME_DIR"] = os.path.join(tmp, "rt")
                os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, "cfg")
                os.makedirs(os.environ["XDG_RUNTIME_DIR"], exist_ok=True)
                self.assertEqual(base.runtime_dir(), os.environ["XDG_RUNTIME_DIR"])
                priv = base.private_dir(os.path.join(tmp, "priv"))
                self.assertTrue(os.path.isdir(priv))
                self.assertEqual(os.stat(priv).st_mode & 0o777, 0o700)
                self.assertEqual(base.config_dir(), os.path.join(tmp, "cfg", "computer-use-linux"))
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    def test_parse_combo_and_term_payload(self):
        self.assertEqual(base.parse_combo("Control+Win+Return"), (["ctrl", "super"], "enter"))
        self.assertEqual(base.parse_combo("ctrl++"), (["ctrl"], "+"))
        with self.assertRaises(ValueError):
            base.parse_combo("")
        with self.assertRaises(ValueError):
            base.parse_combo("bogusmod+a")

        self.assertEqual(base.term_key_bytes("C-c"), "\x03")
        self.assertEqual(base.term_key_bytes("enter"), "\r")
        self.assertEqual(base.term_payload("pwd", True, ["C-c"]), "pwd\x03\r")
        with self.assertRaises(ValueError):
            base.term_payload("", False, [])


if __name__ == "__main__":
    unittest.main()
