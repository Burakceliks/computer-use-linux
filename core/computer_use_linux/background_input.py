"""Arka plan girdi yönlendiricisi — kullanıcının faresini/odağını çalmadan girdi.

Desteklenen arka plan kanalları (agent-sh/computer-use-linux MIT tasarımından
uyarlanmıştır):
  * Klavye:
      - `browser_tab` verildiğinde -> CDP DevTools (`devtools.py`)
      - Öğe `ref` verildiğinde -> AT-SPI `EditableText.insert_text` / eylem (`gui.py`)
      - Hyprland `window_ref` -> `send_key_state` soket yığını (`hyprland_bg.py`)
  * Fare (`click_at`, `drag`, `scroll`):
      - KDE Plasma Wayland / GNOME Wayland -> sanal tablet kalemi & dokunmatik (`virtual_pen.py`)

İstenen kanal mevcut değilse kullanıcının odak/imlecini SESSİZCE çalmaz;
nedenini ve çözümünü söyleyen açık bir hata döndürür.
"""
from __future__ import annotations

import os
from typing import Optional

from . import devtools, hyprland_bg, virtual_pen


def capabilities(platform_name: str = "") -> dict:
    """Bu makinede arka plan girdi kanallarının durumu."""
    routes: list[str] = []
    notes: dict[str, str] = {}
    pen_ok, pen_msg = virtual_pen.available(platform_name)
    if pen_ok:
        routes.append("virtual-pen")
    notes["pointer"] = pen_msg

    if os.environ.get("CUL_DEVTOOLS") or os.environ.get("COMPUTER_USE_LINUX_DEVTOOLS"):
        routes.append("devtools")
    if hyprland_bg.hypr_socket_path():
        routes.append("hyprland-sendkeystate")
    routes.append("atspi-editable")
    return {"routes": routes, **notes}


def deliver_type(cul, text: str, window_ref: Optional[str] = None,
                 ref: Optional[str] = None, browser_tab: Optional[str] = None) -> dict:
    if browser_tab:
        return devtools.insert_text(browser_tab, text)
    if ref:
        gui = cul._gui()
        bref = cul._live(ref)
        res = gui.insert_text(bref, text)
        if not res.get("ok"):
            raise RuntimeError(res.get("error") or "AT-SPI arka plan yazma başarısız")
        return res
    if window_ref and getattr(cul.desktop, "name", "") == "hyprland":
        if not window_ref.startswith("win:"):
            raise ValueError("Hyprland arka plan girdisi win:... ref'i ister")
        presses = hyprland_bg.text_to_key_presses(text)
        cnt = hyprland_bg.send_key_state(window_ref[4:], presses)
        return {"ok": True, "route": "hyprland-sendkeystate", "sent": cnt}
    raise RuntimeError(
        "bu hedef için arka plan klavye kanalı yok (öğe ref'i, CUL_DEVTOOLS ile browser_tab "
        "veya Hyprland penceresi gerekir)"
    )


def deliver_key(cul, combo: str, window_ref: Optional[str] = None,
                ref: Optional[str] = None, browser_tab: Optional[str] = None) -> dict:
    if browser_tab:
        return devtools.press_key(browser_tab, combo)
    if ref:
        gui = cul._gui()
        bref = cul._live(ref)
        if not gui.element_key_action(bref, combo):
            raise RuntimeError(
                f"öğede arka plan tuş eylemi yok ({combo!r}; Enter/Space düğme, bağlantı, kutuda çalışır)"
            )
        return {"ok": True, "route": "atspi-action"}
    if window_ref and getattr(cul.desktop, "name", "") == "hyprland":
        if not window_ref.startswith("win:"):
            raise ValueError("Hyprland arka plan girdisi win:... ref'i ister")
        press = hyprland_bg.chord_to_key_press(combo)
        cnt = hyprland_bg.send_key_state(window_ref[4:], [press])
        return {"ok": True, "route": "hyprland-sendkeystate", "sent": cnt}
    raise RuntimeError(
        "bu hedef için arka plan tuş kanalı yok (öğe ref'i, CUL_DEVTOOLS ile browser_tab "
        "veya Hyprland penceresi gerekir)"
    )


def _desktop_bounds(cul) -> tuple[int, int, int, int]:
    scr = [s for s in cul.screens() if s.get("w") and s.get("h")]
    if not scr:
        return (0, 0, 1920, 1080)
    x0 = min(int(s["x"]) for s in scr)
    y0 = min(int(s["y"]) for s in scr)
    x1 = max(int(s["x"]) + int(s["w"]) for s in scr)
    y1 = max(int(s["y"]) + int(s["h"]) for s in scr)
    return (x0, y0, max(1, x1 - x0), max(1, y1 - y0))


def _ensure_pen_route(cul) -> None:
    pname = getattr(cul.desktop, "name", "")
    ok, msg = virtual_pen.available(pname)
    if not ok:
        raise RuntimeError(f"arka plan fare kanalı kullanılamıyor: {msg}")


def deliver_click(cul, x: int, y: int, button: str = "left", count: int = 1,
                  pen: Optional[virtual_pen.VirtualPen] = None) -> dict:
    if pen is None:
        _ensure_pen_route(cul)
    sx, sy, sw, sh = _desktop_bounds(cul)
    ax = virtual_pen.to_axis(x, sx, sw)
    ay = virtual_pen.to_axis(y, sy, sh)
    own = pen is None
    p = pen or virtual_pen.VirtualPen()
    try:
        p.click(ax, ay, button=button, count=count)
    finally:
        if own:
            p.close()
    route = "kwin-pen" if "kde" in getattr(cul.desktop, "name", "") else "gnome-pen"
    return {"ok": True, "route": route, "x": x, "y": y}


def deliver_drag(cul, x1: int, y1: int, x2: int, y2: int, steps: int = 12,
                 pen: Optional[virtual_pen.VirtualPen] = None) -> dict:
    if pen is None:
        _ensure_pen_route(cul)
    sx, sy, sw, sh = _desktop_bounds(cul)
    ax1, ay1 = virtual_pen.to_axis(x1, sx, sw), virtual_pen.to_axis(y1, sy, sh)
    ax2, ay2 = virtual_pen.to_axis(x2, sx, sw), virtual_pen.to_axis(y2, sy, sh)
    own = pen is None
    p = pen or virtual_pen.VirtualPen()
    try:
        p.drag(ax1, ay1, ax2, ay2, steps=steps)
    finally:
        if own:
            p.close()
    route = "kwin-pen" if "kde" in getattr(cul.desktop, "name", "") else "gnome-pen"
    return {"ok": True, "route": route}


def deliver_scroll(cul, dy: int, dx: int = 0, at: Optional[tuple[int, int]] = None,
                   touch: Optional[virtual_pen.VirtualTouch] = None) -> dict:
    if touch is None:
        _ensure_pen_route(cul)
    bounds = _desktop_bounds(cul)
    if at is None:
        aw = None
        try:
            aw = cul.desktop.active_window()
        except Exception:
            pass
        if aw and aw.w > 0 and aw.h > 0:
            px, py = aw.x + aw.w // 2, aw.y + aw.h // 2
        else:
            px, py = bounds[0] + bounds[2] // 2, bounds[1] + bounds[3] // 2
    else:
        px, py = int(at[0]), int(at[1])
    own = touch is None
    t = touch or virtual_pen.VirtualTouch()
    try:
        t.pan_scroll(px, py, dy, dx, screen_rect=bounds)
    finally:
        if own:
            t.close()
    route = "kwin-touch" if "kde" in getattr(cul.desktop, "name", "") else "gnome-touch"
    return {"ok": True, "route": route}
