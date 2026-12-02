"""wlroots / Wayland / tiling bileşimcileri — Sway, i3, Hyprland, niri ve labwc.

Sway/i3/Hyprland kendi IPC'leri (`swaymsg`, `i3-msg`, `hyprctl`) üzerinden,
niri doğrudan Unix soketi (veya `niri msg`), labwc ise `$XDG_RUNTIME_DIR/labwc.sock`
üzerinden konuşur.

niri ve labwc protokol detayları agent-sh/computer-use-linux (MIT) projesinden
uyarlanmıştır.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import socket
import stat
import subprocess
from typing import Optional

from .base import Unsupported, WinInfo


def _run_json(cmd: list[str]):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unsupported(f"{cmd[0]} çalıştırılamadı: {e}")
    if r.returncode != 0:
        raise Unsupported(f"{' '.join(cmd)} başarısız: {r.stderr.strip() or r.stdout.strip()}")
    try:
        return json.loads(r.stdout)
    except ValueError as e:
        raise Unsupported(f"{cmd[0]} çıktısı JSON değil: {e}")


def _run(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unsupported(f"{cmd[0]} çalıştırılamadı: {e}")
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} başarısız: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


# ---------------------------------------------------------------- Sway
class Sway:
    name = "sway"

    @staticmethod
    def available() -> bool:
        return shutil.which("swaymsg") is not None

    def windows(self) -> list[WinInfo]:
        tree = _run_json(["swaymsg", "-t", "get_tree", "-r"])
        out: list[WinInfo] = []

        def walk(node, scratch: bool) -> None:
            is_scratch = scratch or node.get("name") == "__i3_scratch"
            for ch in node.get("nodes", []) + node.get("floating_nodes", []):
                walk(ch, is_scratch)
            if node.get("type") in ("con", "floating_con") and node.get("pid"):
                r = node.get("rect") or {}
                app = node.get("app_id") or (node.get("window_properties") or {}).get("class", "")
                out.append(WinInfo(id=str(node["id"]), title=node.get("name") or "",
                                   app=app or "", pid=node.get("pid"),
                                   x=r.get("x", 0), y=r.get("y", 0),
                                   w=r.get("width", 0), h=r.get("height", 0),
                                   active=bool(node.get("focused")),
                                   minimized=is_scratch))  # başka çalışma alanı ≠ simge durumu

        walk(tree, False)
        return out

    def act(self, wid: str, action: str) -> bool:
        cmd = {"activate": "focus", "close": "kill", "minimize": "move scratchpad"}.get(action)
        if cmd is None:
            raise ValueError(f"bilinmeyen pencere eylemi: {action}")
        win = next((w for w in self.windows() if w.id == wid), None)
        if win is None:
            return False
        if action == "activate" and win.minimized:
            # scratchpad'deki (simge durumundaki) pencereyi önce döşemeye geri getir
            _run(["swaymsg", f"[con_id={wid}] scratchpad show, floating disable"])
        _run(["swaymsg", f"[con_id={wid}] {cmd}"])
        return True

    @staticmethod
    def pointer_pos() -> Optional[tuple[int, int]]:
        return None  # Sway IPC imleç konumu vermez

    # Fare: Sway'in kendi `seat cursor` komutu — portal ya da ydotool gerekmez.
    _BUTTONS = {"left": "button1", "middle": "button2", "right": "button3"}

    @staticmethod
    def move(x: float, y: float) -> None:
        _run(["swaymsg", f"seat - cursor set {int(round(x))} {int(round(y))}"])

    def button(self, button: str, pressed: bool) -> None:
        name = self._BUTTONS.get(button)
        if name is None:
            raise ValueError(f"bilinmeyen düğme: {button}")
        _run(["swaymsg", f"seat - cursor {'press' if pressed else 'release'} {name}"])

    @staticmethod
    def scroll(dy: int, dx: int = 0) -> None:
        # `seat cursor press button4/5` Sway 1.10'da axis üretmiyor; wlroots
        # sanal faresi imlecin altındaki yüzeye gerçek tekerlek olayı yollar.
        from .. import wl_vpointer
        wl_vpointer.scroll(dy, dx)

    def move_window(self, wid: str, x: int, y: int) -> bool:
        if not any(w.id == wid for w in self.windows()):
            return False
        _run(["swaymsg", f"[con_id={wid}] floating enable, move position {int(x)} {int(y)}"])
        return True

    def resize_window(self, wid: str, w: int, h: int) -> bool:
        if int(w) <= 0 or int(h) <= 0:
            raise ValueError(f"geçersiz pencere boyutu: {w}x{h}")
        if not any(win.id == wid for win in self.windows()):
            return False
        _run(["swaymsg", f"[con_id={wid}] resize set width {int(w)} px height {int(h)} px"])
        return True


# ---------------------------------------------------------------- i3 (X11)
class I3:
    """i3 pencere yöneticisi — `i3-msg` IPC üzerinden."""
    name = "i3"

    @staticmethod
    def available() -> bool:
        if shutil.which("i3-msg") is None:
            return False
        if os.environ.get("I3SOCK"):
            return True
        desk = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
        return "i3" in desk

    def windows(self) -> list[WinInfo]:
        tree = _run_json(["i3-msg", "-t", "get_tree", "-r"])
        out: list[WinInfo] = []

        def walk(node, scratch: bool) -> None:
            is_scratch = scratch or node.get("name") == "__i3_scratch"
            for ch in node.get("nodes", []) + node.get("floating_nodes", []):
                walk(ch, is_scratch)
            if node.get("type") in ("con", "floating_con") and node.get("window"):
                r = node.get("rect") or {}
                props = node.get("window_properties") or {}
                app = props.get("class") or props.get("instance") or ""
                out.append(WinInfo(id=str(node["id"]), title=node.get("name") or "",
                                   app=app, pid=node.get("pid"),
                                   x=r.get("x", 0), y=r.get("y", 0),
                                   w=r.get("width", 0), h=r.get("height", 0),
                                   active=bool(node.get("focused")),
                                   minimized=is_scratch))

        walk(tree, False)
        return out

    def act(self, wid: str, action: str) -> bool:
        cmd = {"activate": "focus", "close": "kill", "minimize": "move scratchpad"}.get(action)
        if cmd is None:
            raise ValueError(f"bilinmeyen pencere eylemi: {action}")
        win = next((w for w in self.windows() if w.id == wid), None)
        if win is None:
            return False
        if action == "activate" and win.minimized:
            _run(["i3-msg", f"[con_id={wid}] scratchpad show, floating disable"])
        _run(["i3-msg", f"[con_id={wid}] {cmd}"])
        return True

    def move_window(self, wid: str, x: int, y: int) -> bool:
        if not any(w.id == wid for w in self.windows()):
            return False
        _run(["i3-msg", f"[con_id={wid}] floating enable, move position {int(x)} {int(y)}"])
        return True

    def resize_window(self, wid: str, w: int, h: int) -> bool:
        if int(w) <= 0 or int(h) <= 0:
            raise ValueError(f"geçersiz pencere boyutu: {w}x{h}")
        if not any(win.id == wid for win in self.windows()):
            return False
        _run(["i3-msg", f"[con_id={wid}] resize set width {int(w)} px height {int(h)} px"])
        return True


# ------------------------------------------------------------- Hyprland
class Hyprland:
    name = "hyprland"
    _MIN_WS = "special:cul_min"

    @staticmethod
    def available() -> bool:
        return shutil.which("hyprctl") is not None

    def windows(self) -> list[WinInfo]:
        clients = _run_json(["hyprctl", "clients", "-j"])
        active = _run_json(["hyprctl", "activewindow", "-j"]) or {}
        out = []
        for c in clients:
            if not c.get("mapped", True):
                continue
            (x, y), (w, h) = c.get("at", (0, 0)), c.get("size", (0, 0))
            ws = (c.get("workspace") or {}).get("name", "")
            out.append(WinInfo(id=c["address"], title=c.get("title") or "",
                               app=c.get("class") or c.get("initialClass") or "",
                               pid=c.get("pid"), x=x, y=y, w=w, h=h,
                               active=c["address"] == active.get("address"),
                               minimized=ws.startswith("special:") or bool(c.get("hidden"))))
        return out

    def act(self, wid: str, action: str) -> bool:
        wins = {w.id: w for w in self.windows()}
        if wid not in wins:
            return False
        target = f"address:{wid}"
        if action == "activate":
            if wins[wid].minimized:
                _run(["hyprctl", "dispatch", "movetoworkspace", f"e+0,{target}"])
            _run(["hyprctl", "dispatch", "focuswindow", target])
        elif action == "close":
            _run(["hyprctl", "dispatch", "closewindow", target])
        elif action == "minimize":
            # Hyprland'de simge durumu yok; gizli özel çalışma alanı bunun karşılığı
            _run(["hyprctl", "dispatch", "movetoworkspacesilent", f"{self._MIN_WS},{target}"])
        else:
            raise ValueError(f"bilinmeyen pencere eylemi: {action}")
        return True

    @staticmethod
    def pointer_pos() -> Optional[tuple[int, int]]:
        try:
            d = _run_json(["hyprctl", "cursorpos", "-j"])
            return int(d["x"]), int(d["y"])
        except (Unsupported, KeyError, TypeError, ValueError):
            return None

    def move_window(self, wid: str, x: int, y: int) -> bool:
        if not any(w.id == wid for w in self.windows()):
            return False
        _run(["hyprctl", "dispatch", "movewindowpixel", f"exact {int(x)} {int(y)},address:{wid}"])
        return True

    def resize_window(self, wid: str, w: int, h: int) -> bool:
        if int(w) <= 0 or int(h) <= 0:
            raise ValueError(f"geçersiz pencere boyutu: {w}x{h}")
        if not any(win.id == wid for win in self.windows()):
            return False
        _run(["hyprctl", "dispatch", "resizewindowpixel", f"exact {int(w)} {int(h)},address:{wid}"])
        return True


# ------------------------------------------------------------------ niri
def _is_unix_socket(path: str) -> bool:
    try:
        return stat.S_ISSOCK(os.stat(path).st_mode)
    except OSError:
        return False


def _niri_name_matches(stem: str, display: str) -> bool:
    # stem: "<display>.<pid>"
    prefix = display + "."
    if not stem.startswith(prefix):
        return False
    tail = stem[len(prefix):]
    return tail.isdigit()


def _niri_socket_path() -> Optional[str]:
    explicit = os.environ.get("NIRI_SOCKET")
    if explicit:
        if not _is_unix_socket(explicit):
            raise Unsupported(f"NIRI_SOCKET geçerli bir Unix soketi değil: {explicit}")
        return explicit
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    disp = os.environ.get("WAYLAND_DISPLAY")
    if not runtime or not disp:
        return None
    disp_name = os.path.basename(disp)
    if not disp_name:
        return None
    try:
        entries = os.listdir(runtime)
    except OSError:
        return None
    cands = []
    for name in entries:
        if name.startswith("niri.") and name.endswith(".sock"):
            stem = name[len("niri."):-len(".sock")]
            full = os.path.join(runtime, name)
            if _niri_name_matches(stem, disp_name) and _is_unix_socket(full):
                cands.append(full)
    if len(cands) == 1:
        return cands[0]
    return None


class Niri:
    """niri Wayland bileşimcisi — Unix soketi + `niri msg` IPC (MIT: agent-sh)."""
    name = "niri"
    _TIMEOUT = 2.0
    _MAX_REPLY = 8 * 1024 * 1024

    @staticmethod
    def available() -> bool:
        try:
            if _niri_socket_path() is not None:
                return True
        except Unsupported:
            pass
        if shutil.which("niri") is not None:
            desk = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
            return "niri" in desk or bool(os.environ.get("NIRI_SOCKET"))
        return False

    @classmethod
    def _socket_query(cls, sock_path: str, payload_line: str) -> str:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(cls._TIMEOUT)
        try:
            s.connect(sock_path)
            s.sendall((payload_line.rstrip("\n") + "\n").encode("utf-8"))
            buf = bytearray()
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                nl = chunk.find(b"\n")
                if nl >= 0:
                    buf.extend(chunk[:nl + 1])
                    break
                buf.extend(chunk)
                if len(buf) > cls._MAX_REPLY:
                    raise Unsupported("niri IPC yanıtı 8 MiB sınırını aştı")
        except OSError as e:
            raise Unsupported(f"niri IPC soketine bağlanılamadı: {e}") from e
        finally:
            s.close()
        if not buf.endswith(b"\n"):
            raise Unsupported("niri IPC bağlantısı tam yanıt gelmeden kapandı")
        return buf.decode("utf-8", errors="replace")

    @staticmethod
    def _parse_reply(raw: str, key: str):
        text = raw.strip()
        if not text:
            raise Unsupported("niri IPC boş yanıt döndürdü")
        try:
            val = json.loads(text)
        except ValueError as e:
            raise Unsupported(f"niri JSON yanıtı geçersiz: {e}") from e
        if isinstance(val, dict) and ("Ok" in val or "Err" in val):
            if "Err" in val:
                raise Unsupported(f"niri IPC hatası: {val['Err']}")
            ok_val = val["Ok"]
            if isinstance(ok_val, dict) and key in ok_val:
                return ok_val[key]
            if ok_val == "Handled":
                return ok_val
            raise Unsupported(f"niri IPC yanıtında '{key}' yok")
        return val

    @classmethod
    def _request(cls, request_json: str, cli_args: list[str], key: str):
        sock = _niri_socket_path()
        if sock is not None:
            raw = cls._socket_query(sock, request_json)
            return cls._parse_reply(raw, key)
        if shutil.which("niri") is not None:
            return _run_json(["niri", "msg", "--json", *cli_args])
        raise Unsupported("niri IPC soketi veya `niri` komutu bulunamadı")

    @staticmethod
    def _uniform_scale(outputs: dict) -> Optional[float]:
        scales = []
        for out in (outputs or {}).values():
            log = (out or {}).get("logical") if isinstance(out, dict) else None
            if not log:
                continue
            sc = log.get("scale")
            if isinstance(sc, (int, float)) and math.isfinite(sc) and sc > 0:
                scales.append(float(sc))
            else:
                return None
        if not scales:
            return None
        if any(abs(s - scales[0]) > 1e-4 for s in scales[1:]):
            return None
        return scales[0]

    def screens(self) -> list[dict]:
        outputs = self._request('"Outputs"', ["outputs"], "Outputs")
        res = []
        if isinstance(outputs, dict):
            for name, out in outputs.items():
                log = (out or {}).get("logical") or {}
                w, h = log.get("width", 0), log.get("height", 0)
                if w > 0 and h > 0:
                    res.append({"name": name, "x": int(log.get("x", 0)),
                                "y": int(log.get("y", 0)), "w": int(w), "h": int(h)})
        return res

    def windows(self) -> list[WinInfo]:
        raw_wins = self._request('"Windows"', ["windows"], "Windows")
        try:
            outputs = self._request('"Outputs"', ["outputs"], "Outputs")
            workspaces = self._request('"Workspaces"', ["workspaces"], "Workspaces")
        except Unsupported:
            outputs, workspaces = {}, []
        scale = self._uniform_scale(outputs if isinstance(outputs, dict) else {})
        ws_out = {}
        if isinstance(workspaces, list):
            for ws in workspaces:
                if isinstance(ws, dict) and ws.get("id") is not None and ws.get("output"):
                    ws_out[ws["id"]] = ws["output"]
        out_geo = {}
        if isinstance(outputs, dict):
            for name, o in outputs.items():
                log = (o or {}).get("logical")
                if log:
                    out_geo[name] = (log.get("x", 0), log.get("y", 0))

        res: list[WinInfo] = []
        for w in raw_wins or []:
            lay = w.get("layout") or {}
            sz = lay.get("window_size") or lay.get("tile_size")
            tpos = lay.get("tile_pos_in_workspace_view")
            bx = by = bw = bh = 0
            if scale and sz and len(sz) == 2 and tpos and len(tpos) == 2:
                ox = oy = 0.0
                oname = ws_out.get(w.get("workspace_id"))
                if oname and oname in out_geo:
                    ox, oy = out_geo[oname]
                off = lay.get("window_offset_in_tile") if lay.get("window_size") else [0.0, 0.0]
                if off is not None and len(off) == 2 and sz[0] > 0 and sz[1] > 0:
                    bx = int(round((ox + tpos[0] + off[0]) * scale))
                    by = int(round((oy + tpos[1] + off[1]) * scale))
                    bw = max(0, int(round(sz[0] * scale)))
                    bh = max(0, int(round(sz[1] * scale)))
            res.append(WinInfo(
                id=str(w["id"]),
                title=w.get("title") or "",
                app=w.get("app_id") or "",
                pid=w.get("pid"),
                x=bx, y=by, w=bw, h=bh,
                active=bool(w.get("is_focused")),
                minimized=bool(w.get("is_minimized")),
            ))
        return res

    def act(self, wid: str, action: str) -> bool:
        try:
            num_id = int(wid)
        except ValueError:
            raise ValueError(f"geçersiz niri pencere kimliği: {wid!r}")
        if not any(w.id == str(num_id) for w in self.windows()):
            return False
        if action == "activate":
            self._request(json.dumps({"Action": {"FocusWindow": {"id": num_id}}}),
                          ["action", "focus-window", "--id", str(num_id)], "Handled")
            return True
        if action == "close":
            self._request(json.dumps({"Action": {"CloseWindow": {"id": num_id}}}),
                          ["action", "close-window", "--id", str(num_id)], "Handled")
            return True
        if action == "minimize":
            raise Unsupported("niri pencere küçültmeyi (minimize) desteklemiyor")
        raise ValueError(f"bilinmeyen pencere eylemi: {action}")


# ----------------------------------------------------------------- labwc
def _labwc_window_id(pid: int, app_id: Optional[str], title: Optional[str]) -> int:
    """Selkies/labwc için kararlı 53-bit FNV-1a pencere kimliği."""
    h = 0xCBF29CE484222325
    mask64 = 0xFFFFFFFFFFFFFFFF
    buf = bytearray(int(pid).to_bytes(4, "little", signed=False))
    for part in (app_id or "", title or ""):
        enc = part.encode("utf-8", errors="replace")
        buf.extend(len(enc).to_bytes(8, "little"))
        buf.extend(enc)
    for b in buf:
        h ^= b
        h = (h * 0x100000001B3) & mask64
    return h & ((1 << 53) - 1)


class Labwc:
    """labwc (Selkies/IPC) pencere listesi (MIT: agent-sh)."""
    name = "labwc"
    _TIMEOUT = 2.0
    _MAX_REPLY = 4 * 1024 * 1024

    @staticmethod
    def socket_path() -> Optional[str]:
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if not runtime:
            return None
        p = os.path.join(runtime, "labwc.sock")
        return p if _is_unix_socket(p) else None

    @classmethod
    def available(cls) -> bool:
        return cls.socket_path() is not None

    @classmethod
    def _query(cls, command: str) -> str:
        path = cls.socket_path()
        if path is None:
            raise Unsupported("labwc.sock bulunamadı")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(cls._TIMEOUT)
        try:
            s.connect(path)
            s.sendall((command + "\n").encode("utf-8"))
            buf = bytearray()
            while True:
                chunk = s.recv(8192)
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > cls._MAX_REPLY:
                    raise Unsupported("labwc IPC yanıtı 4 MiB sınırını aştı")
        except OSError as e:
            raise Unsupported(f"labwc soket hatası: {e}") from e
        finally:
            s.close()
        text = buf.decode("utf-8", errors="replace")
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict) and parsed.get("error"):
                raise Unsupported(str(parsed["error"]))
        except ValueError:
            pass
        return text

    @classmethod
    def windows(cls) -> list[WinInfo]:
        raw = cls._query("LIST_WINDOWS")
        try:
            items = json.loads(raw)
        except ValueError as e:
            raise Unsupported(f"labwc LIST_WINDOWS JSON değil: {e}") from e
        if not isinstance(items, list):
            raise Unsupported("labwc pencere listesi beklenmeyen biçimde")
        out = []
        for w in items:
            pid = int(w.get("pid") or 0)
            app = w.get("app_id")
            title = w.get("title")
            wid = _labwc_window_id(pid, app, title)
            out.append(WinInfo(
                id=str(wid), title=title or "", app=app or "", pid=pid or None,
                x=0, y=0, w=0, h=0,
                active=bool(w.get("focused")), minimized=bool(w.get("minimized")),
            ))
        return out

    @classmethod
    def act(cls, wid: str, action: str) -> bool:
        wins = [w for w in cls.windows() if w.id == wid]
        if not wins:
            return False
        if len(wins) > 1:
            raise Unsupported("labwc pencere kimliği belirsiz (aynı pid/app/başlık)")
        if action not in ("activate", "close", "minimize"):
            raise ValueError(f"bilinmeyen pencere eylemi: {action}")
        cmd_map = {"activate": "FOCUS_WINDOW", "close": "CLOSE_WINDOW", "minimize": "MINIMIZE_WINDOW"}
        try:
            cls._query(f"{cmd_map[action]} {wins[0].pid}")
            return True
        except Unsupported as e:
            raise Unsupported(f"labwc.sock pencere eylemini desteklemiyor: {e}") from e
