"""GNOME Shell pencere yönetimi — eklenti D-Bus + Introspect yedeği.

Öncelik: paketli `computer-use-linux@m3lonxd` GNOME Shell eklentisi
(`io.github.m3lonxd.ComputerUseLinux.WindowControl`). Eklenti yüklü değilse
(salt okuma) `org.gnome.Shell.Introspect.GetWindows` denenir.

Eklenti protokolü agent-sh/computer-use-linux (MIT) projesinden uyarlanmıştır.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from .base import Unsupported, WinInfo

UUID = "computer-use-linux@m3lonxd"
SERVICE_NAME = "io.github.m3lonxd.ComputerUseLinux.WindowControl"
OBJECT_PATH = "/io/github/m3lonxd/ComputerUseLinux/WindowControl"
INTROSPECT_SVC = "org.gnome.Shell.Introspect"
INTROSPECT_PATH = "/org/gnome/Shell/Introspect"


def _extension_source_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "gnome-shell-extension" / UUID


def _extension_dest_dir() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(data_home) / "gnome-shell" / "extensions" / UUID


def install_extension() -> tuple[bool, str]:
    """GNOME Shell eklentisini kur ve etkinleştir."""
    src = _extension_source_dir()
    if not (src / "extension.js").is_file() or not (src / "metadata.json").is_file():
        return False, f"eklenti kaynağı bulunamadı: {src}"
    dest = _extension_dest_dir()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, dirs_exist_ok=True)
    if shutil.which("gnome-extensions"):
        r = subprocess.run(["gnome-extensions", "enable", UUID],
                           capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            note = (r.stderr or r.stdout).strip()
            return True, f"kopyalandı: {dest} (oturumu kapatıp açın; enable: {note})"
    return True, f"kuruldu ve etkinleştirildi: {dest} (Wayland'de yeni oturum gerekebilir)"


def _bus():
    from .._dbus import session_bus
    return session_bus()


class GnomeShell:
    """GNOME Shell pencere yöneticisi sağlayıcısı."""
    name = "gnome"

    @staticmethod
    def _has_extension(bus) -> bool:
        import dbus
        try:
            proxy = bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus")
            return bool(dbus.Interface(proxy, "org.freedesktop.DBus").NameHasOwner(SERVICE_NAME))
        except Exception:
            return False

    @classmethod
    def _ext_iface(cls):
        import dbus
        bus = _bus()
        if not cls._has_extension(bus):
            return None
        return dbus.Interface(bus.get_object(SERVICE_NAME, OBJECT_PATH), SERVICE_NAME)

    @classmethod
    def available(cls) -> bool:
        try:
            bus = _bus()
        except Exception:
            return False
        if cls._has_extension(bus):
            return True
        # Introspect yedeği GNOME 46+ altında varsayılan kapalı olabilir;
        # gerçekten çalışıyorsa kabul et, hata verirse hayır.
        try:
            import dbus
            iface = dbus.Interface(bus.get_object(INTROSPECT_SVC, INTROSPECT_PATH), INTROSPECT_SVC)
            iface.GetWindows(timeout=1.5)
            return True
        except Exception:
            return False

    @staticmethod
    def _parse_ext_windows(raw: str) -> list[WinInfo]:
        items = json.loads(raw)
        out: list[WinInfo] = []
        for w in items or []:
            b = w.get("bounds") or {}
            out.append(WinInfo(
                id=str(w["window_id"]),
                title=str(w.get("title") or ""),
                app=str(w.get("app_id") or w.get("wm_class") or ""),
                pid=int(w["pid"]) if w.get("pid") is not None else None,
                x=int(b.get("x", 0)),
                y=int(b.get("y", 0)),
                w=int(b.get("width", 0)),
                h=int(b.get("height", 0)),
                active=bool(w.get("focused")),
                minimized=bool(w.get("hidden")),
            ))
        return out

    @staticmethod
    def _parse_introspect_windows(raw: dict) -> list[WinInfo]:
        out: list[WinInfo] = []
        for wid, props in (raw or {}).items():
            title = str(props.get("title") or "")
            app = str(props.get("app-id") or props.get("wm-class") or "")
            pid = props.get("pid")
            w = int(props.get("width", 0))
            h = int(props.get("height", 0))
            x = int(props.get("x", 0))
            y = int(props.get("y", 0))
            out.append(WinInfo(
                id=str(wid), title=title, app=app,
                pid=int(pid) if pid is not None else None,
                x=x, y=y, w=w, h=h,
                active=bool(props.get("has-focus", False)),
                minimized=bool(props.get("is-hidden", False)),
            ))
        return out

    def windows(self) -> list[WinInfo]:
        iface = self._ext_iface()
        if iface is not None:
            return self._parse_ext_windows(str(iface.ListWindows()))
        import dbus
        bus = _bus()
        intro = dbus.Interface(bus.get_object(INTROSPECT_SVC, INTROSPECT_PATH), INTROSPECT_SVC)
        try:
            return self._parse_introspect_windows(intro.GetWindows())
        except Exception as e:
            raise Unsupported(
                f"GNOME Shell pencere listesi alınamadı ({e}) — "
                "`computer-use-linux setup-gnome` ile eklentiyi kurun"
            ) from e

    def act(self, wid: str, action: str) -> bool:
        iface = self._ext_iface()
        if iface is None:
            raise Unsupported(
                "GNOME Wayland'de pencere eylemleri için eklenti gerekli — "
                "`computer-use-linux setup-gnome` çalıştırın"
            )
        try:
            num = int(wid)
        except ValueError:
            raise ValueError(f"geçersiz GNOME pencere kimliği: {wid!r}")
        if action == "activate":
            ok, _msg = iface.ActivateWindow(num)
            return bool(ok)
        if action == "close":
            ok, _msg = iface.CloseWindow(num)
            return bool(ok)
        if action == "minimize":
            ok, _msg = iface.MinimizeWindow(num)
            return bool(ok)
        raise ValueError(f"bilinmeyen pencere eylemi: {action}")

    def move_window(self, wid: str, x: int, y: int) -> bool:
        iface = self._ext_iface()
        if iface is None:
            raise Unsupported("GNOME eklentisi gerekli (`computer-use-linux setup-gnome`)")
        ok, _msg = iface.MoveWindow(int(wid), int(x), int(y))
        return bool(ok)

    def resize_window(self, wid: str, w: int, h: int) -> bool:
        if int(w) <= 0 or int(h) <= 0:
            raise ValueError(f"geçersiz pencere boyutu: {w}x{h}")
        iface = self._ext_iface()
        if iface is None:
            raise Unsupported("GNOME eklentisi gerekli (`computer-use-linux setup-gnome`)")
        ok, _msg = iface.ResizeWindow(int(wid), int(w), int(h))
        return bool(ok)

    def screens(self) -> list[dict]:
        iface = self._ext_iface()
        if iface is None:
            return []
        try:
            mons = json.loads(str(iface.GetMonitorLayout()))
            return [{"name": f"monitor-{m.get('index', i)}", "x": int(m["x"]), "y": int(m["y"]),
                     "w": int(m["width"]), "h": int(m["height"])}
                    for i, m in enumerate(mons or [])]
        except Exception:
            return []
