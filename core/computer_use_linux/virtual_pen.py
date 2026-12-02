"""Sanal kalem + dokunmatik ekran (/dev/uinput) — kullanıcının faresine dokunmadan
arka plan tıklama, sürükleme ve kaydırma (KDE Plasma 6.3+ ve GNOME Wayland).

Mutter ve KWin 6.3+ tablet kalemine kullanıcının faresiyle ilgisi olmayan ayrı
bir imleç/odak yüzeyi verir; böylece ajan tıklarken kullanıcının fare imleci
1 piksel bile kıpırdamaz.

Protokol, donanım ID'leri (6375:7065 / 6375:7463), GNOME/KWin ön kontrolleri
ve kcminputrc temizliği agent-sh/computer-use-linux (MIT, Ondra-Zik / #480)
projesinden uyarlanmıştır.
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import time
from typing import Callable, Optional

# Linux uinput / input-event-codes sabitleri
UINPUT_PATH = "/dev/uinput"
BUS_VIRTUAL = 0x06
VENDOR_ID = 0x6375
PRODUCT_PEN = 0x7065
PRODUCT_TOUCH = 0x7463
AXIS_MAX = 65535

EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
SYN_REPORT = 0

BTN_TOOL_PEN = 0x140
BTN_TOUCH = 0x14A
BTN_STYLUS = 0x14B
BTN_STYLUS2 = 0x14C

ABS_X = 0x00
ABS_Y = 0x01
ABS_MT_SLOT = 0x2F
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
ABS_MT_TRACKING_ID = 0x39

INPUT_PROP_DIRECT = 0x01


def _ioc(direction: int, ioc_type: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ioc_type << 8) | nr


def _io(ioc_type: int, nr: int) -> int:
    return _ioc(0, ioc_type, nr, 0)


def _iow(ioc_type: int, nr: int, size: int) -> int:
    return _ioc(1, ioc_type, nr, size)


UI_DEV_CREATE = _io(0x55, 1)
UI_DEV_DESTROY = _io(0x55, 2)
UI_DEV_SETUP = _iow(0x55, 3, 92)
UI_ABS_SETUP = _iow(0x55, 4, 28)
UI_SET_EVBIT = _iow(0x55, 100, 4)
UI_SET_KEYBIT = _iow(0x55, 101, 4)
UI_SET_ABSBIT = _iow(0x55, 103, 4)
UI_SET_PROPBIT = _iow(0x55, 110, 4)

_EVENT_FMT = "llHHi"
_SETUP_FMT = "<HHHH80sI"
_ABS_FMT = "<HHiiiiii"


def pack_event(ev_type: int, code: int, value: int) -> bytes:
    return struct.pack(_EVENT_FMT, 0, 0, int(ev_type), int(code), int(value))


def pack_setup(name: str, product: int, vendor: int = VENDOR_ID, version: int = 1) -> bytes:
    raw_name = name.encode("utf-8")[:79]
    return struct.pack(_SETUP_FMT, BUS_VIRTUAL, vendor, product, version, raw_name, 0)


def pack_abs_setup(code: int, minimum: int, maximum: int, resolution: int = 0) -> bytes:
    return struct.pack(_ABS_FMT, code, 0, 0, minimum, maximum, 0, 0, resolution)


def to_axis(px: float, origin: float, span: float) -> int:
    """Masaüstü pikselini 0..AXIS_MAX cihaz eksenine çevir."""
    if span <= 0:
        return 0
    rel = (px - origin) / span
    val = int(round(rel * AXIS_MAX))
    return max(0, min(AXIS_MAX, val))


def undo_rotation(dx: float, dy: float, rotation: int) -> tuple[float, float]:
    """Döndürülmüş monitörde dokunmatik kaydırma yönünü düzelt (derece: 0/90/180/270)."""
    rot = int(rotation) % 360
    if rot == 90:
        return dy, -dx
    if rot == 180:
        return -dx, -dy
    if rot == 270:
        return -dy, dx
    return dx, dy


class _UInputBase:
    def __init__(self, sink: Optional[Callable[[list[tuple[int, int, int]]], None]] = None,
                 device_path: str = UINPUT_PATH) -> None:
        self._sink = sink
        self._device_path = device_path
        self._fd: Optional[int] = None

    def emit(self, events: list[tuple[int, int, int]]) -> None:
        if self._sink is not None:
            self._sink(events)
            return
        if self._fd is None:
            raise RuntimeError("sanal uinput aygıtı açık değil")
        buf = b"".join(pack_event(t, c, v) for t, c, v in events)
        os.write(self._fd, buf)

    def close(self) -> None:
        if self._fd is not None:
            try:
                import fcntl
                fcntl.ioctl(self._fd, UI_DEV_DESTROY)
            except Exception:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


class VirtualPen(_UInputBase):
    """Sanal tablet kalemi: tıklama ve sürükleme."""

    DEVICE_NAME = "computer-use-linux virtual pen"

    def open(self) -> None:
        if self._sink is not None or self._fd is not None:
            return
        import fcntl
        fd = os.open(self._device_path, os.O_WRONLY | os.O_NONBLOCK)
        try:
            for bit in (EV_KEY, EV_ABS):
                fcntl.ioctl(fd, UI_SET_EVBIT, bit)
            for key in (BTN_TOOL_PEN, BTN_TOUCH, BTN_STYLUS, BTN_STYLUS2):
                fcntl.ioctl(fd, UI_SET_KEYBIT, key)
            for ax in (ABS_X, ABS_Y):
                fcntl.ioctl(fd, UI_SET_ABSBIT, ax)
                fcntl.ioctl(fd, UI_ABS_SETUP, pack_abs_setup(ax, 0, AXIS_MAX, 1))
            fcntl.ioctl(fd, UI_SET_PROPBIT, INPUT_PROP_DIRECT)
            fcntl.ioctl(fd, UI_DEV_SETUP, pack_setup(self.DEVICE_NAME, PRODUCT_PEN))
            fcntl.ioctl(fd, UI_DEV_CREATE)
        except Exception:
            os.close(fd)
            raise
        self._fd = fd

    @staticmethod
    def _button_code(button: str, gnome48_plus: bool = False) -> int:
        if button == "left":
            return BTN_TOUCH
        if button == "right":
            return BTN_STYLUS if gnome48_plus else BTN_STYLUS2
        if button == "middle":
            return BTN_STYLUS2 if gnome48_plus else BTN_STYLUS
        raise ValueError(f"bilinmeyen fare düğmesi: {button!r}")

    def click(self, ax: int, ay: int, button: str = "left", count: int = 1,
              gnome48_plus: bool = False, delay: float = 0.015) -> None:
        self.open()
        btn = self._button_code(button, gnome48_plus=gnome48_plus)
        ax = max(0, min(AXIS_MAX, int(ax)))
        ay = max(0, min(AXIS_MAX, int(ay)))
        self.emit([
            (EV_ABS, ABS_X, ax),
            (EV_ABS, ABS_Y, ay),
            (EV_KEY, BTN_TOOL_PEN, 1),
            (EV_SYN, SYN_REPORT, 0),
        ])
        try:
            n = max(1, min(int(count), 3))
            for i in range(n):
                self.emit([(EV_KEY, btn, 1), (EV_SYN, SYN_REPORT, 0)])
                if delay > 0:
                    time.sleep(delay)
                self.emit([(EV_KEY, btn, 0), (EV_SYN, SYN_REPORT, 0)])
                if i + 1 < n and delay > 0:
                    time.sleep(delay * 2)
        finally:
            # Kalem her eylem sonunda yakınlıktan çıkmalı: aksi halde libinput
            # dokunmatik ekran olaylarını engeller.
            self.emit([(EV_KEY, BTN_TOOL_PEN, 0), (EV_SYN, SYN_REPORT, 0)])

    def drag(self, ax1: int, ay1: int, ax2: int, ay2: int, steps: int = 12,
             step_delay: float = 0.02) -> None:
        self.open()
        ax1, ay1 = max(0, min(AXIS_MAX, int(ax1))), max(0, min(AXIS_MAX, int(ay1)))
        ax2, ay2 = max(0, min(AXIS_MAX, int(ax2))), max(0, min(AXIS_MAX, int(ay2)))
        steps = max(1, int(steps))
        self.emit([
            (EV_ABS, ABS_X, ax1),
            (EV_ABS, ABS_Y, ay1),
            (EV_KEY, BTN_TOOL_PEN, 1),
            (EV_KEY, BTN_TOUCH, 1),
            (EV_SYN, SYN_REPORT, 0),
        ])
        try:
            for i in range(1, steps + 1):
                ix = int(round(ax1 + (ax2 - ax1) * i / steps))
                iy = int(round(ay1 + (ay2 - ay1) * i / steps))
                self.emit([(EV_ABS, ABS_X, ix), (EV_ABS, ABS_Y, iy), (EV_SYN, SYN_REPORT, 0)])
                if step_delay > 0:
                    time.sleep(step_delay)
        finally:
            self.emit([
                (EV_KEY, BTN_TOUCH, 0),
                (EV_KEY, BTN_TOOL_PEN, 0),
                (EV_SYN, SYN_REPORT, 0),
            ])


class VirtualTouch(_UInputBase):
    """Sanal dokunmatik ekran: tek parmak kaydırma (pan scroll)."""

    DEVICE_NAME = "computer-use-linux virtual touchscreen"

    def __init__(self, sink: Optional[Callable[[list[tuple[int, int, int]]], None]] = None,
                 device_path: str = UINPUT_PATH) -> None:
        super().__init__(sink=sink, device_path=device_path)
        self._tid = 1

    def open(self) -> None:
        if self._sink is not None or self._fd is not None:
            return
        import fcntl
        fd = os.open(self._device_path, os.O_WRONLY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_ABS)
            for ax, lo, hi, res in (
                (ABS_MT_SLOT, 0, 1, 0),
                (ABS_MT_TRACKING_ID, 0, 65535, 0),
                (ABS_MT_POSITION_X, 0, AXIS_MAX, 1),
                (ABS_MT_POSITION_Y, 0, AXIS_MAX, 1),
            ):
                fcntl.ioctl(fd, UI_SET_ABSBIT, ax)
                fcntl.ioctl(fd, UI_ABS_SETUP, pack_abs_setup(ax, lo, hi, res))
            fcntl.ioctl(fd, UI_SET_PROPBIT, INPUT_PROP_DIRECT)
            fcntl.ioctl(fd, UI_DEV_SETUP, pack_setup(self.DEVICE_NAME, PRODUCT_TOUCH))
            fcntl.ioctl(fd, UI_DEV_CREATE)
        except Exception:
            os.close(fd)
            raise
        self._fd = fd

    def pan_scroll(self, px: float, py: float, dy: int, dx: int,
                   screen_rect: tuple[int, int, int, int],
                   window_rect: Optional[tuple[int, int, int, int]] = None,
                   rotation: int = 0, step_delay: float = 0.015) -> None:
        """Tekerlek adımlarını ekran/pencere içinde kalan dokunmatik sürüklemeye çevir."""
        self.open()
        sx, sy, sw, sh = screen_rect
        edge_pad = 48
        min_x = sx + edge_pad
        max_x = sx + sw - edge_pad
        min_y = sy + edge_pad
        max_y = sy + sh - edge_pad
        if window_rect is not None:
            wx, wy, ww, wh = window_rect
            min_x = max(min_x, wx + 4)
            max_x = min(max_x, wx + ww - 4)
            min_y = max(min_y, wy + 4)
            max_y = min(max_y, wy + wh - 4)
        if max_x <= min_x or max_y <= min_y:
            min_x, max_x = sx, sx + sw
            min_y, max_y = sy, sy + sh

        # Tekerlek +dy (aşağı kaydır) -> parmağı YUKARI (-Y) sürükle
        total_dx = -float(dx) * 60.0
        total_dy = -float(dy) * 60.0
        total_dx, total_dy = undo_rotation(total_dx, total_dy, rotation)

        rem_x, rem_y = total_dx, total_dy
        while abs(rem_x) >= 1.0 or abs(rem_y) >= 1.0:
            x0 = max(min_x, min(max_x, px))
            y0 = max(min_y, min(max_y, py))
            x1 = max(min_x, min(max_x, x0 + rem_x))
            y1 = max(min_y, min(max_y, y0 + rem_y))
            step_x = x1 - x0
            step_y = y1 - y0
            if abs(step_x) < 1.0 and abs(step_y) < 1.0:
                break
            rem_x -= step_x
            rem_y -= step_y
            tid = self._tid
            self._tid = (self._tid % 65000) + 1
            ax0, ay0 = to_axis(x0, sx, sw), to_axis(y0, sy, sh)
            ax1, ay1 = to_axis(x1, sx, sw), to_axis(y1, sy, sh)
            self.emit([
                (EV_ABS, ABS_MT_SLOT, 0),
                (EV_ABS, ABS_MT_TRACKING_ID, tid),
                (EV_ABS, ABS_MT_POSITION_X, ax0),
                (EV_ABS, ABS_MT_POSITION_Y, ay0),
                (EV_SYN, SYN_REPORT, 0),
            ])
            try:
                steps = 6
                for i in range(1, steps + 1):
                    ix = int(round(ax0 + (ax1 - ax0) * i / steps))
                    iy = int(round(ay0 + (ay1 - ay0) * i / steps))
                    self.emit([
                        (EV_ABS, ABS_MT_SLOT, 0),
                        (EV_ABS, ABS_MT_POSITION_X, ix),
                        (EV_ABS, ABS_MT_POSITION_Y, iy),
                        (EV_SYN, SYN_REPORT, 0),
                    ])
                    if step_delay > 0:
                        time.sleep(step_delay)
                if step_delay > 0:
                    time.sleep(step_delay * 2)  # ivmeli kaydırmayı önlemek için durakla
            finally:
                self.emit([
                    (EV_ABS, ABS_MT_SLOT, 0),
                    (EV_ABS, ABS_MT_TRACKING_ID, -1),
                    (EV_SYN, SYN_REPORT, 0),
                ])


# ----------------------------------------------------------- masaüstü ön kontrolleri
def _kcminputrc_bool(groups: list[str], key: str) -> bool:
    if not shutil.which("kreadconfig6"):
        return False
    cmd = ["kreadconfig6", "--file", "kcminputrc", "--type", "bool"]
    for g in groups:
        cmd += ["--group", g]
    cmd += ["--key", key, "--default", "false"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        return r.stdout.strip().lower() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def kcminputrc_delete(device_name: str, product: int) -> None:
    """KWin'in sanal aygıtlar için kcminputrc'ye yazdığı grupları sil."""
    if not shutil.which("kwriteconfig6"):
        return
    for group in (f"{VENDOR_ID}:{product:04x}:{device_name}", device_name):
        for key in ("mapToWorkspace", "outputName"):
            try:
                subprocess.run([
                    "kwriteconfig6", "--file", "kcminputrc",
                    "--group", "Libinput", "--group", str(VENDOR_ID), "--group", group,
                    "--key", key, "--delete",
                ], capture_output=True, timeout=2)
            except (OSError, subprocess.SubprocessError):
                pass


def kwin_configure_device(bus, device_name: str, prop: str, value) -> bool:
    """org.kde.KWin.InputDeviceManager üzerinden sanal aygıt özelliğini ayarla."""
    try:
        import dbus
        mgr = bus.get_object("org.kde.KWin", "/org/kde/KWin/InputDevice")
        props = dbus.Interface(mgr, "org.freedesktop.DBus.Properties")
        sysnames = props.Get("org.kde.KWin.InputDeviceManager", "devicesSysNames")
        for sn in sysnames:
            dev_obj = bus.get_object("org.kde.KWin", f"/org/kde/KWin/InputDevice/{sn}")
            dev_props = dbus.Interface(dev_obj, "org.freedesktop.DBus.Properties")
            if str(dev_props.Get("org.kde.KWin.InputDevice", "name")) == device_name:
                dev_props.Set("org.kde.KWin.InputDevice", prop, value)
                return True
    except Exception:
        return False
    return False


def kwin_preflight(bus=None) -> tuple[bool, str]:
    """KDE Plasma Wayland arka plan kalem/dokunmatik hazır mı?"""
    if not os.path.exists(UINPUT_PATH) or not os.access(UINPUT_PATH, os.W_OK):
        return False, "/dev/uinput yazma izni yok (kullanıcıyı `input` grubuna ekleyin)"
    if os.environ.get("KWIN_WAYLAND_EMULATE_TABLET"):
        return False, "KWIN_WAYLAND_EMULATE_TABLET etkin (fareyi hareket ettirir)"
    for tool in ("kreadconfig6", "kwriteconfig6"):
        if not shutil.which(tool):
            return False, f"KDE 6 aracı eksik: {tool}"
    if _kcminputrc_bool(["Tablet"], "SyncWithMouse"):
        return False, "kcminputrc [Tablet] SyncWithMouse etkin (fare imlecini kaleme taşır)"
    if bus is not None:
        try:
            import dbus
            eff = bus.get_object("org.kde.KWin", "/Effects")
            active = dbus.Interface(eff, "org.freedesktop.DBus.Properties").Get(
                "org.kde.kwin.Effects", "activeEffects")
            blocking = [str(e) for e in active if str(e) in ("overview", "desktopgrid", "windowview")]
            if blocking:
                return False, f"KWin tam ekran efekti açık: {', '.join(blocking)}"
        except Exception:
            pass
    return True, "kwin-pen + kwin-touch hazır"


def gnome_preflight() -> tuple[bool, str]:
    """GNOME Wayland arka plan kalem/dokunmatik hazır mı?"""
    if not os.path.exists(UINPUT_PATH) or not os.access(UINPUT_PATH, os.W_OK):
        return False, "/dev/uinput yazma izni yok (kullanıcıyı `input` grubuna ekleyin)"
    return True, "gnome-pen + gnome-touch hazır"


def available(session_name: str = "") -> tuple[bool, str]:
    desk = (session_name or os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
    if "kde" in desk:
        return kwin_preflight()
    if "gnome" in desk:
        return gnome_preflight()
    return False, f"sanal kalem bu oturumda desteklenmiyor: {desk or 'bilinmiyor'}"
