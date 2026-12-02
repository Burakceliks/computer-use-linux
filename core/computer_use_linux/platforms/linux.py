"""Linux masaüstü — oturuma göre en doğrudan kanalı seçer.

    pencereler   KWin betiği (KDE) → hyprctl (Hyprland) → swaymsg (Sway) → EWMH (X11)
    giriş        XTEST (X11, izinsiz) → RemoteDesktop portalı (Wayland: KDE, GNOME,
                 wlroots) → wtype/ydotool/xdotool
    ekran        spectacle / grim / gnome-screenshot / scrot → Xlib (X11)
    terminaller  Konsole D-Bus + tmux

Her kanal ayrı bir sağlayıcıdır (kwin.py, wlroots.py, x11.py, portal_input.py);
facade yalnızca bu sınıfı görür.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from typing import Optional

from ..models import Screenshot
from ._png import png_size
from .base import Cap, Desktop, Terminal, Unsupported, WinInfo


def session_kind() -> str:
    """'kde-wayland', 'gnome-wayland', 'sway', 'hyprland', 'niri', 'labwc', 'wayland', 'i3', 'x11' ya da 'tty'."""
    desk = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
    stype = (os.environ.get("XDG_SESSION_TYPE") or "").lower()
    wayland = bool(os.environ.get("WAYLAND_DISPLAY")) or stype == "wayland"
    if wayland:
        if "kde" in desk:
            return "kde-wayland"
        if "gnome" in desk:
            return "gnome-wayland"
        if os.environ.get("SWAYSOCK") or "sway" in desk:
            return "sway"
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in desk:
            return "hyprland"
        if os.environ.get("NIRI_SOCKET") or "niri" in desk:
            return "niri"
        rt = os.environ.get("XDG_RUNTIME_DIR") or ""
        if "labwc" in desk or (rt and os.path.exists(os.path.join(rt, "labwc.sock"))):
            return "labwc"
        return "wayland"
    if os.environ.get("DISPLAY"):
        if os.environ.get("I3SOCK") or "i3" in desk:
            return "i3"
        return "x11"
    return "tty"


_KIND_TTL = 600.0


def _kind_file() -> str:
    from .base import runtime_dir
    return os.path.join(runtime_dir(), "computer-use-linux-kinds.json")


def _session_sig(name: str) -> str:
    """Kanal seçiminin geçerli olduğu oturum: aynı ekran + aynı D-Bus."""
    parts = [name] + [os.environ.get(k, "") for k in (
        "DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_SESSION_ID",
        "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE")]
    return hashlib.sha1("\0".join(parts).encode()).hexdigest()[:16]


class LinuxDesktop(Desktop):
    def __init__(self) -> None:
        self.name = session_kind()
        self._x11 = None
        self._wm: Optional[str] = None
        self._input: Optional[str] = None
        self._watch = None
        self._sig = _session_sig(self.name)
        cached = self._load_kinds()
        if cached:
            self._wm, self._input = cached.get("wm"), cached.get("input")

    # ------------------------------------------------- kanal seçimi önbelleği
    # Pencere/giriş kanalını bulmak D-Bus yoklaması ister (KWin, portal); her
    # CLI sürecinde yeniden yapılmasın. Bir kanal hata verirse önbellek silinir.
    def _load_kinds(self) -> Optional[dict]:
        if os.environ.get("CUL_KIND_CACHE", "1") == "0":
            return None
        try:
            with open(_kind_file()) as f:
                d = json.load(f).get(self._sig)
        except (OSError, ValueError, AttributeError):
            return None
        if not d or time.time() - float(d.get("t", 0)) > _KIND_TTL:
            return None
        return d

    def _save_kinds(self) -> None:
        if self._wm is None or self._input is None:
            return
        if os.environ.get("CUL_KIND_CACHE", "1") == "0":
            return
        try:
            path = _kind_file()
            tmp = f"{path}.{os.getpid()}.tmp"
            with open(tmp, "w") as f:
                json.dump({self._sig: {"wm": self._wm, "input": self._input,
                                       "t": time.time()}}, f)
            os.replace(tmp, path)
        except OSError:
            pass

    def forget_kinds(self) -> None:
        self._wm = self._input = None
        try:
            os.remove(_kind_file())
        except OSError:
            pass

    # ------------------------------------------------------- kanal seçimi
    def _x11_ok(self) -> bool:
        if self.name not in ("x11", "i3"):
            return False  # XWayland yalnızca X uygulamalarını görür; yanıltıcı olur
        from . import x11
        return x11.available()[0]

    def _x(self):
        if self._x11 is None:
            from .x11 import X11
            self._x11 = X11()
        return self._x11

    def _wm_kind(self) -> str:
        """Pencere listesini veren kanal: kwin | gnome | hyprland | sway | niri | labwc | i3 | x11 | ''."""
        if self._wm is None:
            from .. import kwin
            from .gnome_ext import GnomeShell
            from .wlroots import Hyprland, I3, Labwc, Niri, Sway
            if kwin.available():
                self._wm = "kwin"
            elif self.name == "gnome-wayland" and GnomeShell.available():
                self._wm = "gnome"
            elif self.name == "hyprland" and Hyprland.available():
                self._wm = "hyprland"
            elif self.name == "sway" and Sway.available():
                self._wm = "sway"
            elif self.name in ("niri", "wayland") and Niri.available():
                self._wm = "niri"
            elif self.name in ("labwc", "wayland") and Labwc.available():
                self._wm = "labwc"
            elif self.name == "i3" and I3.available():
                self._wm = "i3"
            elif self._x11_ok():
                self._wm = "x11"
            else:
                self._wm = ""
            self._save_kinds()
        return self._wm

    def _wm_provider(self):
        from .gnome_ext import GnomeShell
        from .wlroots import Hyprland, I3, Labwc, Niri, Sway
        return {
            "gnome": GnomeShell, "hyprland": Hyprland, "sway": Sway,
            "niri": Niri, "labwc": Labwc, "i3": I3,
        }[self._wm_kind()]()

    def _input_kind(self) -> str:
        """Giriş kanalı: x11 | portal | tools | ''."""
        if self._input is None:
            from .. import input as inp
            from .. import portal_input
            if self._x11_ok():
                self._input = "x11"
            elif portal_input.available()[0]:
                self._input = "portal"
            elif any(inp.available_tools().values()):
                self._input = "tools"
            else:
                self._input = ""
            self._save_kinds()
        return self._input

    # ------------------------------------------------------------ yetenekler
    def caps(self) -> dict[str, Cap]:
        return {
            "windows": self._windows_cap(),
            "input": self._input_cap(),
            "screenshot": self._shot_cap(),
            "terminals": self._terminals_cap(),
        }

    def _windows_cap(self) -> Cap:
        kind = self._wm_kind()
        if kind:
            label = {"kwin": "KWin", "gnome": "GNOME Shell", "hyprland": "Hyprland IPC",
                     "sway": "Sway IPC", "niri": "niri IPC", "labwc": "labwc IPC",
                     "i3": "i3 IPC", "x11": "X11 EWMH"}[kind]
            return Cap(True, f"{label}: ekrandaki tüm pencereler")
        needs = {"hyprland": ["hyprctl"], "sway": ["swaymsg"], "i3": ["i3-msg"],
                 "niri": ["NIRI_SOCKET / niri"], "gnome-wayland": ["computer-use-linux setup-gnome"],
                 "x11": ["python-xlib"]}
        return Cap(False, f"{self.name}: pencere listesi alınamıyor — yalnızca "
                          "erişilebilirlik ağacı yayınlayan pencereler",
                   needs.get(self.name, []))

    def _input_cap(self) -> Cap:
        from .. import input as inp
        from .. import portal_input
        kind = self._input_kind()
        if kind == "x11":
            from . import x11
            return Cap(True, x11.available()[1])
        if kind == "portal":
            return Cap(True, portal_input.available()[1])
        sway = self._wm_kind() == "sway"
        if kind == "tools":
            tools = [t for t, ok_ in inp.available_tools().items() if ok_]
            if sway:
                return Cap(True, f"fare: Sway IPC; klavye: {', '.join(tools)}")
            mouse = any(t in tools for t in ("ydotool", "xdotool"))
            return Cap(True, f"klavye: {', '.join(tools)}"
                       + ("" if mouse else " (fare için RemoteDesktop portalı ya da ydotool gerekir)"))
        if sway:
            return Cap(True, "fare: Sway IPC (klavye için wtype gerekir)", ["wtype"])
        return Cap(False, portal_input.available()[1],
                   ["xdg-desktop-portal (RemoteDesktop)", "python3-dbus", "python3-gi"]
                   if self.name != "x11" else ["python-xlib"])

    def _shot_cap(self) -> Cap:
        tool = next((t for _, t in self._shot_tools("x") if shutil.which(t)), None)
        if tool:
            return Cap(True, tool)
        if self._x11_ok():
            return Cap(True, "xlib (kök pencere)")
        if self.name == "gnome-wayland":
            from .. import gnome_shot, portal_input
            if portal_input.use_mutter() and gnome_shot.mutter_available():
                return Cap(True, "Mutter ScreenCast (gst-launch-1.0 pipewiresrc)")
            return Cap(True, "xdg-desktop-portal Screenshot (ilk kullanımda onay ister)")
        return Cap(False, "ekran görüntüsü aracı yok", ["spectacle | grim | gnome-screenshot | scrot"])

    def _terminals_cap(self) -> Cap:
        try:
            n = len(self.terminals())
        except Exception as e:
            return Cap(False, str(e))
        return Cap(True, f"{n} açık terminal (Konsole D-Bus + tmux + kitty + wezterm + screen)")

    def gui_backend(self):
        from ..backends.gui import GuiBackend
        return GuiBackend()

    def setup(self) -> list[tuple[str, bool, str]]:
        from .. import portal_input
        steps = []
        try:
            r = subprocess.run(["busctl", "--user", "set-property", "org.a11y.Bus",
                                "/org/a11y/bus", "org.a11y.Status", "IsEnabled", "b", "true"],
                               capture_output=True)
            steps.append(("erişilebilirlik ağacı açıldı (yeni açılan uygulamalar için)",
                          r.returncode == 0, r.stderr.decode().strip()))
        except OSError as e:
            steps.append(("erişilebilirlik ağacı", False, f"busctl yok: {e}"))
        kind = self._input_kind()
        if kind == "x11":
            steps.append(("fare+klavye (XTEST, izin gerekmez)", True, ""))
        elif kind == "portal":
            if not portal_input.running():
                print("Ekranda 'Uzaktan kontrol' izni açılacak: 'Allow restoring on future "
                      "sessions' kutusunu işaretleyip Share'e basın (bir kez).", flush=True)
            try:
                portal_input.ensure()
                steps.append(("fare+klavye servisi çalışıyor", True, portal_input.available()[1]))
            except Exception as e:
                steps.append(("fare+klavye servisi", False, str(e)))
        else:
            steps.append(("fare+klavye", kind == "tools", self._input_cap().detail))
        return steps

    # --------------------------------------------------------------- pencere
    def enable_watch(self) -> None:
        """Uzun ömürlü süreçte KWin pencere listesini sürekli izle (her istekte
        betik yükleyip kaldırmak yerine). Yalnızca KWin'de; hata verirse sessizce
        tek seferlik betiğe dönülür."""
        if os.environ.get("CUL_KWIN_WATCH", "1") == "0":
            return
        self._watch = "lazy"

    def _kwin_windows(self) -> list[dict]:
        from .. import kwin
        if self._watch == "lazy":
            self._watch = kwin.Watcher.start()      # None: desteklenmiyor
        if self._watch is not None:
            got = self._watch.windows()
            if got is not None:
                return got
            self._watch = None                      # izleyici güvenilmez: tek seferliğe dön
        return kwin.windows()

    def windows(self) -> list[WinInfo]:
        kind = self._wm_kind()
        if kind == "kwin":
            try:
                ws = self._kwin_windows()
            except Exception:
                self.forget_kinds()
                raise
            out = [WinInfo(id=w["id"], title=w["title"], app=w["app"], pid=w["pid"],
                           x=w["x"], y=w["y"], w=w["w"], h=w["h"],
                           active=bool(w["active"]), minimized=bool(w.get("minimized")))
                   for w in ws]
        elif kind == "x11":
            out = self._x().windows()
        elif kind:
            out = self._wm_provider().windows()
        else:
            raise Unsupported(self._windows_cap().detail)
        try:
            from ..terminals import enrich_terminal_windows
            enrich_terminal_windows(out)
        except Exception:
            pass
        return out

    def window_action(self, wid: str, action: str) -> bool:
        kind = self._wm_kind()
        if kind == "kwin":
            from .. import kwin
            ok = kwin.act(wid, action)
            if self._watch not in (None, "lazy"):
                self._watch.invalidate()
            return ok
        if kind == "x11":
            return self._x().act(wid, action)
        if kind:
            return self._wm_provider().act(wid, action)
        raise Unsupported(self._windows_cap().detail)

    def move_window(self, wid: str, x: int, y: int) -> bool:
        kind = self._wm_kind()
        if kind == "kwin":
            from .. import kwin
            ok = kwin.move_window(wid, x, y)
            if self._watch not in (None, "lazy"):
                self._watch.invalidate()
            return ok
        if kind == "x11":
            return self._x().move_window(wid, x, y)
        if kind:
            prov = self._wm_provider()
            fn = getattr(prov, "move_window", None)
            if fn is not None:
                return fn(wid, x, y)
        raise Unsupported(f"{kind or self.name}: pencere taşıma desteklenmiyor")

    def resize_window(self, wid: str, w: int, h: int) -> bool:
        kind = self._wm_kind()
        if kind == "kwin":
            from .. import kwin
            ok = kwin.resize_window(wid, w, h)
            if self._watch not in (None, "lazy"):
                self._watch.invalidate()
            return ok
        if kind == "x11":
            return self._x().resize_window(wid, w, h)
        if kind:
            prov = self._wm_provider()
            fn = getattr(prov, "resize_window", None)
            if fn is not None:
                return fn(wid, w, h)
        raise Unsupported(f"{kind or self.name}: pencere boyutlandırma desteklenmiyor")

    # ------------------------------------------------------- fare + klavye
    def _mouse(self) -> str:
        kind = self._input_kind()
        if kind in ("x11", "portal"):
            return kind
        if self._wm_kind() == "sway":
            return "sway"
        from .. import input as inp
        tools = inp.available_tools()
        if tools.get("ydotool") or tools.get("xdotool"):
            return "tools"
        raise Unsupported("fare için RemoteDesktop portalı (xdg-desktop-portal), "
                          "X11 oturumu ya da ydotool gerekli")

    def screens(self) -> list[dict]:
        """KWin, GNOME, niri ya da açık giriş servisinin ekran yayınlarından."""
        try:
            kind = self._wm_kind()
            if kind == "kwin":
                from .. import kwin
                return [{k: o[k] for k in ("name", "x", "y", "w", "h")} for o in kwin.screens()]
            if kind in ("niri", "gnome"):
                scr = self._wm_provider().screens()
                if scr:
                    return scr
        except Exception:
            pass
        from .. import portal_input
        if not portal_input.running():
            return []
        try:
            reply = portal_input.send("STATUS")
            if reply.startswith("OK "):
                return [{"name": st.get("output", ""), "x": st["x"], "y": st["y"],
                         "w": st["w"], "h": st["h"]}
                        for st in json.loads(reply[3:]).get("screens") or []]
        except (OSError, ValueError, KeyError):
            pass
        return []

    def pointer_pos(self) -> Optional[tuple[int, int]]:
        kind = self._wm_kind()
        try:
            if kind == "kwin":
                from .. import kwin
                return kwin.cursor_pos()
            if kind == "x11":
                return self._x().pointer_pos()
            if kind in ("hyprland", "sway"):
                return self._wm_provider().pointer_pos()
        except Exception:
            return None  # konum isteğe bağlı bilgi (imleci geri koymak için)
        return None

    def _portal(self, line: str) -> str:
        from .. import portal_input
        try:
            return portal_input.call(line)
        except (OSError, RuntimeError, TimeoutError):
            self.forget_kinds()       # servis/portal gitti: sonraki çağrı yeniden yoklasın
            raise

    def move(self, x: float, y: float) -> None:
        m = self._mouse()
        if m == "x11":
            self._x().move(x, y)
        elif m == "portal":
            self._portal(f"MOVE {x:.1f} {y:.1f}")
        elif m == "sway":
            self._wm_provider().move(x, y)
        else:
            from .. import input as inp
            if not inp.move_mouse(int(x), int(y)):
                raise RuntimeError("fare taşınamadı (ydotool/xdotool hata verdi)")

    def button(self, button: str, pressed: bool) -> None:
        m = self._mouse()
        if m == "x11":
            self._x().button(button, pressed)
        elif m == "portal":
            self._portal(f"{'DOWN' if pressed else 'UP'} {button}")
        elif m == "sway":
            self._wm_provider().button(button, pressed)
        else:
            raise Unsupported("ydotool/xdotool ile ayrı bas/bırak desteklenmiyor — "
                              "sürükleme için RemoteDesktop portalı gerekli")

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        m = self._mouse()
        if m == "portal":
            # daemon tek çağrıda taşır+tıklar: olaylar arası zamanlama orada ayarlı
            self._portal(f"CLICK {int(x)} {int(y)} {button} {int(count)}")
        elif m in ("x11", "sway"):
            super().click(x, y, button, count)
        else:
            from .. import input as inp
            btn = {"left": 1, "middle": 2, "right": 3}[button]
            for _ in range(max(1, min(int(count), 3))):
                if not inp.click_at(int(x), int(y), btn):
                    raise RuntimeError("tıklanamadı (ydotool/xdotool hata verdi)")

    def click_and_return(self, x: float, y: float, button: str = "left", count: int = 1,
                         back: Optional[tuple[int, int]] = None) -> None:
        if back is not None and self._mouse() == "portal":
            # tık + imleci geri koyma tek komut (eski servis bx by'yi yok sayar)
            self._portal(f"CLICK {int(x)} {int(y)} {button} {int(count)} "
                         f"{int(back[0])} {int(back[1])}")
            return
        super().click_and_return(x, y, button, count, back)

    def scroll(self, dy: int, dx: int = 0) -> None:
        m = self._mouse()
        if m == "x11":
            self._x().scroll(dy, dx)
        elif m == "portal":
            self._portal(f"SCROLL {int(dy)} {int(dx)}")
        elif m == "sway":
            self._wm_provider().scroll(dy, dx)
        else:
            raise Unsupported("kaydırma için RemoteDesktop portalı ya da X11 oturumu gerekli")

    def key(self, combo: str) -> None:
        kind = self._input_kind()
        if kind == "x11":
            self._x().key(combo)
        elif kind == "portal":
            self._portal("KEY " + combo)
        else:
            from .. import input as inp
            if not inp.key(combo):
                raise Unsupported("klavye için RemoteDesktop portalı ya da wtype/ydotool/xdotool gerekli")

    def type_text(self, text: str) -> None:
        kind = self._input_kind()
        if kind == "x11":
            self._x().type_text(text)
        elif kind == "portal":
            from .. import portal_input
            portal_input.type_text(text, paste_combo=self.paste_combo())
        else:
            from .. import input as inp
            if not inp.type_text(text):
                raise Unsupported("yazmak için RemoteDesktop portalı ya da wtype/ydotool/xdotool gerekli")

    def close(self) -> None:
        if self._x11 is not None:
            self._x11.close()
        if self._watch not in (None, "lazy"):
            try:
                self._watch.stop()
            except Exception:
                pass
            self._watch = None

    _TERMINAL_APPS = ("konsole", "kitty", "alacritty", "foot", "wezterm", "terminal",
                      "xterm", "ghostty", "yakuake", "tilix", "terminator")

    def paste_combo(self) -> str:
        """Terminaller ctrl+v'yi yapıştırma olarak değil ^V olarak alır."""
        try:
            w = self.active_window()
        except Exception:
            w = None
        app = (w.app if w else "").lower()
        return "ctrl+shift+v" if any(t in app for t in self._TERMINAL_APPS) else "ctrl+v"

    # ----------------------------------------------------------- ekran
    def _shot_tools(self, path: str) -> list[tuple[list[str], str]]:
        tools = [
            (["spectacle", "-b", "-n", "-o", path], "spectacle"),   # KDE
            (["grim", path], "grim"),                               # wlroots
            (["gnome-screenshot", "-f", path], "gnome-screenshot"),
            (["scrot", "-o", path], "scrot"),                       # X11
        ]
        # Masaüstünün kendi aracı önce: Sway'de spectacle portal diyaloğuna
        # düşer, KDE'de grim hiç çalışmaz.
        first = {"sway": "grim", "hyprland": "grim", "niri": "grim", "labwc": "grim",
                 "wayland": "grim", "gnome-wayland": "gnome-screenshot",
                 "x11": "scrot", "i3": "scrot"}.get(self.name)
        return sorted(tools, key=lambda t: t[1] != first) if first else tools

    def _portal_screenshot(self, path: str, timeout: float = 5.0) -> bool:
        """xdg Screenshot portalı (etkileşimsiz): KWin'den doğrudan alır, ~0.4 sn
        (spectacle ~1.3 sn). Portal dosyayı kullanıcının Resimler klasörüne
        yazar; hemen hedef yola taşınır."""
        import time
        try:
            import dbus
            from gi.repository import GLib
            from .._dbus import session_bus
            bus = session_bus()
            obj = bus.get_object("org.freedesktop.portal.Desktop",
                                 "/org/freedesktop/portal/desktop")
        except Exception:
            return False
        token = f"nexshot{os.getpid()}_{int(time.monotonic() * 1000)}"
        sender = bus.get_unique_name()[1:].replace(".", "_")
        req = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        box: dict = {}
        loop = GLib.MainLoop()

        def on_response(code, results):
            box["code"], box["results"] = int(code), results
            loop.quit()

        match = bus.add_signal_receiver(on_response, "Response",
                                        "org.freedesktop.portal.Request",
                                        "org.freedesktop.portal.Desktop", req)
        timer = 0
        try:
            obj.Screenshot("", {"interactive": False, "handle_token": token},
                           dbus_interface="org.freedesktop.portal.Screenshot",
                           timeout=timeout)
            if "code" not in box:
                timer = GLib.timeout_add(int(timeout * 1000), loop.quit)
                loop.run()
        except dbus.DBusException:
            return False
        finally:
            match.remove()
            if timer and "code" in box:      # zaman aşımı tetiklendiyse kaynak zaten silindi
                GLib.source_remove(timer)
        if box.get("code") != 0:
            return False
        uri = str(box["results"].get("uri", ""))
        if not uri.startswith("file://"):
            return False
        from urllib.parse import unquote
        src = unquote(uri[len("file://"):])
        try:
            shutil.move(src, path)
        except OSError:
            try:
                os.remove(src)   # kullanıcının klasöründe artık bırakma
            except OSError:
                pass
            return False
        return os.path.getsize(path) > 0

    def screenshot_image(self, crop=None):
        """En hızlı yol: giriş servisinin zaten açık ekran yayınındaki son kare
        (~10 ms + kodlama). crop=(x, y, w, h): servis yalnızca o bölgeyi yazar.
        Kullanılamazsa None — çağıran dosya yoluna düşer.
        Dönüş: (PIL görüntüsü, ekran orijini, ölçek)."""
        if os.environ.get("CUL_SHOT_STREAM", "1") == "0":
            return None
        from .. import portal_input
        if not os.path.exists(portal_input.SOCK) and self._input_kind() != "portal":
            return None
        try:
            return portal_input.frame_image(crop)
        except Exception:
            return None   # çoklu ekran, GStreamer eksik, servis yok: eski yol çalışır

    def screenshot(self, path: str) -> Screenshot:
        path = os.path.abspath(path)
        errors = []
        frame = self.screenshot_image()
        if frame is not None:
            img, origin, scale = frame
            img.save(path, compress_level=1)
            return Screenshot(path=path, width=img.width, height=img.height,
                              backend="pipewire", display=os.environ.get("WAYLAND_DISPLAY"),
                              scale=scale, origin=origin)
        if self.name == "kde-wayland" and os.environ.get("CUL_SHOT_PORTAL", "1") != "0":
            if os.path.exists(path):
                os.remove(path)
            if self._portal_screenshot(path):
                w, h = png_size(path)
                return Screenshot(path=path, width=w, height=h, backend="portal",
                                  display=os.environ.get("WAYLAND_DISPLAY"))
        for cmd, tool in self._shot_tools(path):
            if not shutil.which(tool):
                continue
            try:
                if os.path.exists(path):
                    os.remove(path)
                subprocess.run(cmd, timeout=15, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, check=True)
                if os.path.exists(path) and os.path.getsize(path) > 0:
                    w, h = png_size(path)
                    return Screenshot(path=path, width=w, height=h, backend=tool,
                                      display=os.environ.get("WAYLAND_DISPLAY")
                                      or os.environ.get("DISPLAY"))
            except (OSError, subprocess.SubprocessError) as e:
                errors.append(f"{tool}: {e}")
        if self._x11_ok():
            return self._x().screenshot(path)
        if self.name == "gnome-wayland":
            from .. import gnome_shot, portal_input
            try:
                if portal_input.use_mutter() and gnome_shot.mutter_available():
                    gnome_shot.mutter_grab(path)
                    backend = "mutter-screencast"
                else:
                    gnome_shot.portal_grab(path)
                    backend = "portal-screenshot"
                if os.path.exists(path) and os.path.getsize(path) > 0:
                    w, h = png_size(path)
                    return Screenshot(path=path, width=w, height=h, backend=backend,
                                      display=os.environ.get("WAYLAND_DISPLAY"))
            except Exception as e:
                errors.append(f"gnome: {e}")
        raise Unsupported("ekran görüntüsü alınamadı"
                          + (f" ({'; '.join(errors)})" if errors
                             else " — spectacle, grim, gnome-screenshot ya da scrot gerekli"))

    # ------------------------------------------- masaüstündeki terminaller
    def terminals(self) -> list[Terminal]:
        from .. import terminals
        return terminals.list_terminals()

    def terminal_read(self, ref: str, history: int = 0) -> str:
        from .. import terminals
        return terminals.read(ref, history)

    def terminal_send(self, ref: str, text: str = "", enter: bool = False,
                      keys: Optional[list[str]] = None) -> None:
        from .. import terminals
        terminals.send(ref, text, enter=enter, keys=keys)

    def terminal_history_supported(self, ref: str) -> bool:
        from .. import terminals
        return terminals.history_supported(ref)
