#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux.models import Action, Capability, CommandResult, Element, Role, Screenshot, Window


class TestModels(unittest.TestCase):
    def test_element_wrapper_and_render(self):
        child = Element(ref="@s1:e2", role=Role.BUTTON, name="Save", actions=["click"], focused=True)
        wrap = Element(ref="@s1:e1", role=Role.PANEL, actions=["click"], children=[child])
        root = Element(ref="@s1:e0", role=Role.WINDOW, name="App", children=[wrap])
        self.assertTrue(wrap.is_wrapper())
        rendered = root.render()
        self.assertIn("[window] App", rendered)
        self.assertIn("[button] Save", rendered)
        self.assertIn("ref=@s1:e2", rendered)
        d = child.to_dict()
        self.assertEqual(d["role"], "button")
        self.assertTrue(d["focused"])

    def test_window_screenshot_and_command_result(self):
        w = Window(ref="win:{1}", title="Term", app="konsole", pid=42)
        self.assertEqual(w.to_dict(), {"ref": "win:{1}", "title": "Term", "app": "konsole", "pid": 42})
        s = Screenshot(path="/tmp/x.png", width=200, height=100, scale=2.0, origin=(100, 50))
        self.assertEqual(s.to_screen(100, 50), (150, 75))
        cr = CommandResult(output="ok", exit_code=0, session="cul_1")
        self.assertEqual(cr.to_dict()["session"], "cul_1")
        self.assertEqual(Action.CLICK.value, "click")
        self.assertTrue(Capability(name="x11", available=True).available)


if __name__ == "__main__":
    unittest.main()
