#!/usr/bin/env python3
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux import launch


class TestLaunchHelpers(unittest.TestCase):
    def test_is_chromium_by_name_and_marker_file(self):
        self.assertTrue(launch.is_chromium("/usr/bin/chromium"))
        self.assertTrue(launch.is_chromium("Code.exe"))
        self.assertFalse(launch.is_chromium(""))
        self.assertFalse(launch.is_chromium("/usr/bin/gedit"))

        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "custom-app")
            open(exe, "wb").close()
            self.assertFalse(launch.is_chromium(exe))
            open(os.path.join(tmp, "resources.pak"), "wb").close()
            self.assertTrue(launch.is_chromium(exe))

    def test_resolve_nonexistent_and_pid_exe_invalid(self):
        self.assertIsNone(launch.resolve("/definitely/no/such/binary"))
        self.assertIsNone(launch.pid_exe(None))
        self.assertIsNone(launch.pid_exe(-999999))


if __name__ == "__main__":
    unittest.main()
