#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux.backends import tui


class TestTuiBackend(unittest.TestCase):
    def test_key_name_and_keys_to_bytes(self):
        self.assertEqual(tui._key_name("ctrl+c"), "C-c")
        self.assertEqual(tui._key_name("Esc"), "Escape")
        self.assertEqual(tui._key_name("Enter"), "Enter")
        self.assertIsNone(tui._key_name("enter"))
        self.assertEqual(tui._keys_to_bytes("ctrl+c"), b"\x03")
        self.assertEqual(tui._keys_to_bytes("Up"), b"\x1b[A")
        self.assertEqual(tui._keys_to_bytes("hello"), b"hello")

    def test_session_normalization_and_ansi_strip(self):
        self.assertEqual(tui._normalize_session("dev.1:main"), "dev_1_main")
        self.assertEqual(tui._normalize_session(""), "default")
        self.assertEqual(tui._pane("build"), "=build:")
        self.assertEqual(tui._sess("build"), "=build")
        self.assertEqual(tui._strip_ansi("\x1b[31mred\x1b[0m\r\nok"), "red\nok")


if __name__ == "__main__":
    unittest.main()
