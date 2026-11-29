#!/usr/bin/env python3
"""Çekirdek veri modelleri (core/computer_use_linux/models.py) — saf mantık.

Çalıştır:  python3 tests/test_models.py      (ya da: pytest tests/test_models.py)
Ekran, DBus ya da alt süreç gerekmez.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))

from computer_use_linux.models import (  # noqa: E402
    Action, Capability, CommandResult, Element, Role, Screenshot, Window,
)


def _el(ref="r", role=Role.BUTTON, **kw):
    return Element(ref=ref, role=role, **kw)


# ------------------------------------------------------------------ enum'lar
def test_role_is_str_enum_lowercase():
    assert Role.BUTTON == "button"
    assert Role("menu_item") is Role.MENU_ITEM
    assert all(r.value == r.value.lower() for r in Role)


def test_action_values_are_unique_strings():
    values = [a.value for a in Action]
    assert len(values) == len(set(values))
    assert Action.SET_TEXT.value == "set_text"


# ------------------------------------------------------------------ Capability
def test_capability_defaults_are_not_shared():
    a, b = Capability("a", True), Capability("b", False)
    a.needs.append("xdotool")
    assert b.needs == []
    assert a.detail == ""


# ---------------------------------------------------------------- Element.to_dict
def test_to_dict_minimal_omits_optional_fields():
    d = _el(name="Kaydet").to_dict()
    assert d == {"ref": "r", "role": "button", "name": "Kaydet"}


def test_to_dict_includes_optional_fields_when_set():
    d = _el(name="x", value="v", actions=["click"], bounds=(1, 2, 3, 4),
            focused=True, enabled=False).to_dict()
    assert d["value"] == "v"
    assert d["actions"] == ["click"]
    assert d["bounds"] == [1, 2, 3, 4]          # demet → liste (JSON dostu)
    assert d["focused"] is True
    assert d["enabled"] is False


def test_to_dict_children_recursive_and_optional():
    tree = _el("a", Role.FRAME, name="P", children=[_el("b", name="B", children=[_el("c")])])
    full = tree.to_dict()
    assert full["children"][0]["children"][0]["ref"] == "c"
    assert "children" not in tree.to_dict(with_children=False)


def test_to_dict_zero_bounds_still_emitted_as_tuple_is_truthy():
    # (0,0,0,0) boş olmayan bir demet → yazılır
    assert _el(bounds=(0, 0, 0, 0)).to_dict()["bounds"] == [0, 0, 0, 0]


# ------------------------------------------------------------- Element.is_wrapper
def test_is_wrapper_true_for_anonymous_panel():
    assert _el(role=Role.PANEL, actions=["click"]).is_wrapper()
    assert _el(role=Role.UNKNOWN).is_wrapper()
    assert _el(role=Role.PANEL, name="   ").is_wrapper()           # boşluk = isimsiz


def test_is_wrapper_false_when_it_carries_information():
    assert not _el(role=Role.PANEL, name="Araçlar").is_wrapper()
    assert not _el(role=Role.PANEL, value="x").is_wrapper()
    assert not _el(role=Role.PANEL, focused=True).is_wrapper()
    assert not _el(role=Role.PANEL, actions=["click", "toggle"]).is_wrapper()
    assert not _el(role=Role.BUTTON).is_wrapper()                  # rol kap değil


# ----------------------------------------------------------------- Element.render
def test_render_basic_line_without_refs_shows_backend_ref_for_actionable():
    el = _el("a:1", name="Kaydet", actions=["click"])
    root = _el("root", Role.FRAME, name="Pencere", children=[el])
    assert root.render().splitlines() == ["[frame] Pencere", "  [button] Kaydet  <click>  ref=a:1"]


def test_render_root_never_prints_ref():
    assert "ref=" not in _el("x", Role.FRAME, name="W", actions=["click"]).render()


def test_render_flags_value_focus_disabled():
    line = _el(name="Ad", value="deger", actions=["set_text"], focused=True, enabled=False).render()
    assert "= 'deger'" in line
    assert "(*)" in line
    assert "(devre dışı)" in line


def test_render_truncates_name_and_value_and_flattens_newlines():
    line = _el(name="a\nb" + "z" * 100, value="v" * 100).render(max_name=10)
    assert "\n" not in line
    assert line.startswith("[button] a b" + "z" * 7)
    assert "v" * 40 in line and "v" * 41 not in line


def test_render_indent_parameter():
    assert _el(name="N").render(indent=2).startswith("    [button] N")


def test_render_wrapper_children_hoisted_one_level():
    leaf = _el("leaf", name="Tamam", actions=["click"])
    wrapper = _el("w", Role.PANEL, actions=["click"], children=[leaf])
    root = _el("root", Role.FRAME, name="W", children=[wrapper])
    assert root.render().splitlines() == ["[frame] W", "  [button] Tamam  <click>  ref=leaf"]


def test_render_with_refs_maps_to_snapshot_refs_and_hides_unmapped():
    mapped = _el("m", name="A", actions=["click"])
    unmapped = _el("u", name="B", actions=["click"])
    root = _el("root", Role.FRAME, name="W", children=[mapped, unmapped])
    out = root.render(refs={"m": "@s:e1"})
    assert "ref=@s:e1" in out
    assert "ref=u" not in out and "@s" not in out.split("[button] B")[1]


def test_render_interactive_prunes_branches_without_refs():
    keep = _el("k", name="Keep", actions=["click"])
    drop = _el("d", Role.TEXT, name="Dekor")
    root = _el("root", Role.FRAME, name="W", children=[keep, drop])
    out = root.render(refs={"k": "@s:e1"}, interactive=True)
    assert "Keep" in out and "Dekor" not in out


def test_render_wrapper_with_ref_in_map_is_kept():
    w = _el("w", Role.PANEL, actions=["click"])
    root = _el("root", Role.FRAME, name="W", children=[w])
    out = root.render(refs={"w": "@s:e9"})
    assert "[panel]" in out and "ref=@s:e9" in out


def test_has_ref_searches_descendants():
    grand = _el("g")
    root = _el("r", children=[_el("c", children=[grand])])
    assert root._has_ref({"g": "@x"})
    assert not root._has_ref({"nope": "@x"})


# ----------------------------------------------------------------------- Window
def test_window_to_dict_drops_empty_values():
    assert Window(ref="w1").to_dict() == {"ref": "w1"}
    d = Window(ref="w1", title="T", app="a", pid=4242, focused=True, bounds=(1, 2, 3, 4)).to_dict()
    assert d["title"] == "T" and d["app"] == "a" and d["focused"] is True
    assert d["pid"] == 4242 and d["bounds"] == (1, 2, 3, 4)
    # Bilinen özellik: `0 in (None, "", False)` doğru olduğundan pid=0 da elenir.
    assert "pid" not in Window(ref="w1", pid=0).to_dict()


# ------------------------------------------------------------------- Screenshot
def test_screenshot_to_screen_identity_and_scale_and_origin():
    assert Screenshot("p", 10, 10).to_screen(5, 7) == (5, 7)
    assert Screenshot("p", 10, 10, scale=2.0).to_screen(100, 50) == (50, 25)
    assert Screenshot("p", 10, 10, scale=2.0, origin=(-1920, 10)).to_screen(100, 50) == (-1870, 35)


def test_screenshot_to_screen_rounds():
    assert Screenshot("p", 1, 1, scale=3.0).to_screen(1, 2) == (0, 1)


def test_screenshot_to_dict_roundtrips_fields():
    s = Screenshot("/tmp/x.png", 4, 3, display=":0", backend="x11", screen="DP-1", origin=(1, 2))
    d = s.to_dict()
    assert d["path"] == "/tmp/x.png" and d["width"] == 4 and d["screen"] == "DP-1"
    assert d["origin"] == (1, 2) and isinstance(d["taken_at"], float)


# ---------------------------------------------------------------- CommandResult
def test_command_result_defaults_and_to_dict():
    r = CommandResult(output="ok")
    assert r.to_dict() == {"output": "ok", "exit_code": 0, "session": "", "timed_out": False}
    assert CommandResult("x", 2, "s", True).to_dict()["timed_out"] is True


if __name__ == "__main__":
    failed = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"  ✓ {name}")
        except Exception as e:                      # noqa: BLE001
            failed += 1
            print(f"  ✗ {name}: {type(e).__name__}: {e}")
    print(f"MODELS: {len(tests) - failed} geçti, {failed} başarısız")
    raise SystemExit(1 if failed else 0)
