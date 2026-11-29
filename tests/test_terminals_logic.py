#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux import terminals


class TestTerminalsLogic(unittest.TestCase):
    def test_parse_and_history_supported(self):
        self.assertEqual(terminals._parse("tmux:dev:0.1"), ("tmux", "dev:0.1"))
        self.assertEqual(terminals._parse("konsole:1234:2"), ("konsole", "1234:2"))
        self.assertTrue(terminals.history_supported("tmux:dev:0.1"))
        self.assertFalse(terminals.history_supported("konsole:1234:2"))
        with self.assertRaises(ValueError):
            terminals._parse("xterm:1")

    def test_exact_tmux_target(self):
        self.assertEqual(terminals._exact("api:0.1"), "=api:0.1")
        self.assertEqual(terminals._exact("=api:0.1"), "=api:0.1")
        self.assertEqual(terminals._exact("plain"), "plain")


if __name__ == "__main__":
    unittest.main()
