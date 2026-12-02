#!/usr/bin/env python3
"""Offline unit tests for AT-SPI hardening, safe actions, readback, and tree spill/search."""
from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from computer_use_linux import snapshot as snap
from computer_use_linux.backends import gui as gui_mod
from computer_use_linux.models import Element, Role, Window


class _FakeTextIface:
    def __init__(self, text: str = "", caret: int = -1, selection: tuple[int, int] | None = None):
        self.text = text
        self.caret = caret
        self.selection = selection

    def get_character_count(self):
        return len(self.text)

    def get_text(self, start, end):
        return self.text[start:end]

    def get_caret_offset(self):
        return self.caret

    def get_n_selections(self):
        return 1 if self.selection is not None else 0

    def get_selection(self, _idx):
        return self.selection


class _FakeEditableIface:
    def __init__(self, text_iface: _FakeTextIface, set_ok: bool = True, corrupt_to: str | None = None):
        self.ti = text_iface
        self.set_ok = set_ok
        self.corrupt_to = corrupt_to

    def set_text_contents(self, val: str):
        if not self.set_ok:
            return False
        self.ti.text = self.corrupt_to if self.corrupt_to is not None else val
        return True

    def delete_text(self, s0: int, s1: int):
        self.ti.text = self.ti.text[:s0] + self.ti.text[s1:]
        return True

    def insert_text(self, pos: int, text: str, _nbytes: int):
        if self.corrupt_to is not None:
            self.ti.text = self.corrupt_to
        else:
            self.ti.text = self.ti.text[:pos] + text + self.ti.text[pos:]
        return True


class _FakeActionIface:
    def __init__(self, names: list[str]):
        self.names = list(names)
        self.done: list[str] = []

    def get_n_actions(self):
        return len(self.names)

    def get_action_name(self, i: int):
        return self.names[i]

    def do_action(self, i: int):
        self.done.append(self.names[i])


class _FakeStateSet:
    def __init__(self, active_states: set[str]):
        self.active_states = active_states

    def contains(self, st):
        return st in self.active_states


class _FakeAtspiNS:
    class StateType:
        SHOWING = "SHOWING"
        FOCUSED = "FOCUSED"
        ENABLED = "ENABLED"
        ACTIVE = "ACTIVE"
        MULTI_LINE = "MULTI_LINE"
        EDITABLE = "EDITABLE"


class _FakeNode:
    def __init__(self, role_name: str, name: str = "", actions: list[str] | None = None,
                 text_iface: _FakeTextIface | None = None,
                 editable_iface: _FakeEditableIface | None = None,
                 states: set[str] | None = None, children: list["_FakeNode"] | None = None):
        self._role_name = role_name
        self._name = name
        self._action = _FakeActionIface(actions or []) if actions is not None else None
        self._text = text_iface
        self._editable = editable_iface
        self._states = _FakeStateSet(states if states is not None else {"SHOWING", "ENABLED"})
        self.children = list(children or [])

    def get_role_name(self):
        return self._role_name

    def get_name(self):
        return self._name

    def get_action_iface(self):
        return self._action

    def get_text_iface(self):
        return self._text

    def get_editable_text_iface(self):
        return self._editable

    def get_component_iface(self):
        return None

    def get_state_set(self):
        return self._states

    def get_child_count(self):
        return len(self.children)

    def get_child_at_index(self, i: int):
        return self.children[i] if 0 <= i < len(self.children) else None


class TestAtspiHardening(unittest.TestCase):
    def _backend(self):
        b = gui_mod.GuiBackend.__new__(gui_mod.GuiBackend)
        b._Atspi = _FakeAtspiNS
        b._max_depth = 12
        return b

    def test_clean_text_and_secret_element(self):
        self.assertEqual(gui_mod._clean_text("  Hello\ufffcWorld  "), "HelloWorld")
        sec = Element(ref="@s1:e1", role=Role.ENTRY, name="PIN", value="1234", secret=True)
        d = sec.to_dict()
        self.assertTrue(d["secret"])
        self.assertNotIn("value", d)
        rendered = sec.render(detail="minimal")
        self.assertIn("(secret)", rendered)
        self.assertNotIn("1234", rendered)

    def test_element_render_details(self):
        btn = Element(ref="@s1:e1", role=Role.BUTTON, name="Save", actions=["click"], bounds=(10, 20, 80, 30))
        root = Element(ref="win:1", role=Role.WINDOW, name="App", children=[btn])
        self.assertNotIn("<click>", root.render(detail="minimal"))
        self.assertIn("<click>", root.render(detail="compact"))
        self.assertIn("@10,20+80x30", root.render(detail="full"))
        with self.assertRaises(ValueError):
            root.render(detail="bogus")

    def test_safe_click_blocks_entry_activate_and_slider_jump(self):
        b = self._backend()
        entry = _FakeNode("text", "Search", actions=["activate"])
        slider = _FakeNode("slider", "Volume", actions=["jump"])
        btn = _FakeNode("push button", "Submit", actions=["activate", "click"])

        with mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0"}):
            b._resolve = lambda ref: entry
            self.assertFalse(b.click("atspi:0:0/0"))
            self.assertEqual(entry._action.done, [])

            b._resolve = lambda ref: slider
            self.assertFalse(b.click("atspi:0:0/1"))
            self.assertEqual(slider._action.done, [])

            b._resolve = lambda ref: btn
            self.assertTrue(b.click("atspi:0:0/2"))
            self.assertEqual(btn._action.done, ["click"])

    def test_set_text_readback_verification_and_password(self):
        b = self._backend()
        ti = _FakeTextIface("")
        ed = _FakeEditableIface(ti)
        node = _FakeNode("text", "Name", text_iface=ti, editable_iface=ed)
        b._resolve = lambda _r: node
        self.assertTrue(b.set_text("atspi:0:0/0", "hello"))

        ed_bad = _FakeEditableIface(ti, corrupt_to="nope")
        bad_node = _FakeNode("text", "Name", text_iface=ti, editable_iface=ed_bad)
        b._resolve = lambda _r: bad_node
        self.assertFalse(b.set_text("atspi:0:0/0", "hello"))

        # Password fields skip readback mismatch failure
        pw_ti = _FakeTextIface("****")
        pw_ed = _FakeEditableIface(pw_ti, corrupt_to="****")
        pw_node = _FakeNode("password text", "Pass", text_iface=pw_ti, editable_iface=pw_ed)
        b._resolve = lambda _r: pw_node
        self.assertTrue(b.set_text("atspi:0:0/0", "secret123"))

    def test_insert_text_and_element_key_action(self):
        b = self._backend()
        ti = _FakeTextIface("hello world", caret=5, selection=(5, 11))
        ed = _FakeEditableIface(ti)
        single = _FakeNode("text", "Box", text_iface=ti, editable_iface=ed,
                           states={"SHOWING", "ENABLED"})
        b._resolve = lambda _r: single
        res = b.insert_text("atspi:0:0/0", " ENI")
        self.assertTrue(res["ok"] and res["verified"])
        self.assertEqual(ti.text, "hello ENI")

        # Single-line rejects newline
        bad = b.insert_text("atspi:0:0/0", "a\nb")
        self.assertFalse(bad["ok"])
        self.assertTrue(bad.get("no_route"))

        with self.assertRaises(ValueError):
            b.insert_text("atspi:0:0/0", "bad\x00")

        btn = _FakeNode("push button", "Go", actions=["click"])
        b._resolve = lambda _r: btn
        self.assertTrue(b.element_key_action("atspi:0:0/1", "Return"))
        self.assertEqual(btn._action.done, ["click"])
        self.assertFalse(b.element_key_action("atspi:0:0/1", "ctrl+a"))

    def test_focused_info_descends_into_document_web(self):
        b = self._backend()
        editor = _FakeNode("entry", "Body", states={"SHOWING", "ENABLED", "FOCUSED", "EDITABLE"})
        doc = _FakeNode("document web", "Page", states={"SHOWING", "ENABLED", "FOCUSED"},
                        children=[editor])
        win = _FakeNode("frame", "Browser", children=[doc])
        b._resolve = lambda _r: win
        b.windows = lambda: [Window(ref="atspi:0:0", title="Browser", focused=True)]
        info = b.focused_info()
        self.assertIsNotNone(info)
        self.assertEqual(info["raw_role"], "entry")
        self.assertTrue(info["editable"])

    def test_spill_tree_and_search_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CUL_HOME": tmp}):
            item1 = Element(ref="a:0/0/0", role=Role.BUTTON, name="Buy £19.99", actions=["click"])
            item2 = Element(ref="a:0/0/1", role=Role.TEXT, name="Price £42.00")
            item3 = Element(ref="a:0/0/2", role=Role.BUTTON, name="Wishlist item description long enough", actions=["click"])
            item4 = Element(ref="a:0/0/3", role=Role.BUTTON, name="Compare sellers across regions", actions=["click"])
            box = Element(ref="a:0/0", role=Role.PANEL, name="Results", children=[item1, item2, item3, item4])
            other = Element(ref="a:0/1", role=Role.BUTTON, name="Footer £0")
            root = Element(ref="a:0", role=Role.FRAME, name="Shop", children=[box, other])
            s = snap.take(root, [Window(ref="a:0", title="Shop", app="browser", pid=77)])

            # Spill with max_bytes=0
            txt = s.render()
            self.assertGreater(len(txt.encode("utf-8")), 300)
            head, meta = snap.spill_tree(s.sid, txt, 0)
            self.assertIsNotNone(meta)
            self.assertTrue(os.path.isfile(meta["path"]))
            self.assertEqual(stat.S_IMODE(os.stat(meta["path"]).st_mode), 0o600)
            self.assertIn("önbellekte", head)

            # Spill with tight limit
            trunc, meta2 = snap.spill_tree(s.sid, txt, 300)
            self.assertIsNotNone(meta2)
            self.assertIn("kırpıldı", trunc)

            # Search cached snapshot by query and within subtree
            hits = snap.search_snapshot(s.sid, query="£")
            self.assertEqual(hits["total"], 3)
            sub_hits = snap.search_snapshot(s.sid, query="£", within=s.refs["a:0/0/0"])
            self.assertEqual(sub_hits["total"], 1)
            inter_hits = snap.search_snapshot(s.sid, query="£", interactive_only=True)
            self.assertEqual(inter_hits["total"], 2)
            self.assertEqual(inter_hits["nodes"][0]["name"], "Buy £19.99")


if __name__ == "__main__":
    unittest.main()
