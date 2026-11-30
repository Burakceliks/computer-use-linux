#!/usr/bin/env python3
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux import agent, cursor_theme


class TestAgentIdentity(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.icons = Path(home.name) / "icons"

        def theme_dirs(name):
            path = self.icons / name
            return [str(path)] if (path / "cursors").is_dir() else []

        for patch in (
            mock.patch.dict(os.environ, {"CUL_HOME": home.name}),
            mock.patch.object(agent, "_themes_cache", None),
            mock.patch.object(cursor_theme, "_theme_dirs", side_effect=theme_dirs),
            mock.patch.object(cursor_theme, "theme_and_size", return_value=("Bibata-Material-Slate", 24)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_clean_transliteration_and_truncation(self):
        self.assertEqual(agent.clean("Mavi Şahin"), "mavi-sahin")
        self.assertEqual(agent.clean("   "), "")
        long_id = agent.clean("a" * 40)
        self.assertLessEqual(len(long_id), 24)

    def test_color_and_theme_fallback_without_installed_themes(self):
        c1 = agent.color("alpha")
        c2 = agent.color("alpha")
        self.assertEqual(c1, c2)
        self.assertEqual(agent.themes(), [])
        self.assertIsNone(agent.theme("alpha"))

    def test_theme_lookup_uses_installed_theme_distinct_from_system_cursor(self):
        for name in ("Bibata-Material-Sunset", "Bibata-Material-Slate"):
            (self.icons / name / "cursors").mkdir(parents=True)

        self.assertEqual(agent.themes(), ["Bibata-Material-Sunset"])
        self.assertEqual(agent.theme("alpha"), "Bibata-Material-Sunset")


if __name__ == "__main__":
    unittest.main()
