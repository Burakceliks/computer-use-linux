#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux import agent


class TestAgentIdentity(unittest.TestCase):
    def test_clean_transliteration_and_truncation(self):
        self.assertEqual(agent.clean("Mavi Şahin"), "mavi-sahin")
        self.assertEqual(agent.clean("   "), "")
        long_id = agent.clean("a" * 40)
        self.assertLessEqual(len(long_id), 24)
        self.assertTrue(agent.themes())

    def test_color_and_theme_lookup_by_name(self):
        c1 = agent.color("alpha")
        c2 = agent.color("alpha")
        self.assertEqual(c1, c2)
        t = agent.theme("alpha")
        self.assertIsNotNone(t)


if __name__ == "__main__":
    unittest.main()
