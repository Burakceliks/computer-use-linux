import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from computer_use_linux import kwin


class TestKwinLogic(unittest.TestCase):
    def test_pid_alive_and_constants(self):
        self.assertTrue(kwin._pid_alive(os.getpid()))
        self.assertFalse(kwin._pid_alive(999999999))
        self.assertEqual(kwin.WATCH_PREFIX, "cul_watch_")
        self.assertIn("activate", kwin._ACTIONS)
        self.assertIn("close", kwin._ACTIONS)
        self.assertIn("minimize", kwin._ACTIONS)
        for js in (kwin._LIST_JS, kwin._ACT_JS, kwin._CURSOR_JS, kwin._SCREENS_JS):
            self.assertIn("callDBus", js)


if __name__ == "__main__":
    unittest.main()
