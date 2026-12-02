"""Hyprland arka plan girdi ve gizli çalışma alanı pencere yakalama.

`send_key_state` dağıtıcısı sayesinde hedef pencereye odak taşımadan (ve
gizli çalışma alanındayken bile) doğrudan Hyprland kontrol soketinden
`[[BATCH]]` ile tuş gönderir — metin süreç argümanlarında (`/proc/pid/cmdline`)
asla görünmez. `grim -T <id>` ile odaklanmamış pencereyi yakalar.

Tablolar ve soket protokolü agent-sh/computer-use-linux (MIT, src/hyprland_input.rs)
projesinden uyarlanmıştır.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from typing import Optional

from .platforms.base import parse_combo

_SHIFTED_SYM = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7",
    "*": "8", "(": "9", ")": "0", "_": "minus", "+": "equal",
    "{": "bracketleft", "}": "bracketright", "|": "backslash",
    ":": "semicolon", '"': "apostrophe", "~": "grave",
    "<": "comma", ">": "period", "?": "slash",
}
_PLAIN_SYM = {
    " ": "space", "\n": "Return", "\t": "Tab",
    "-": "minus", "=": "equal", "[": "bracketleft", "]": "bracketright",
    "\\": "backslash", ";": "semicolon", "'": "apostrophe", "`": "grave",
    ",": "comma", ".": "period", "/": "slash",
}
_KEY_NAMES = {
    "enter": "Return", "tab": "Tab", "esc": "Escape", "backspace": "BackSpace",
    "delete": "Delete", "insert": "Insert", "home": "Home", "end": "End",
    "pageup": "Prior", "pagedown": "Next", "up": "Up", "down": "Down",
    "left": "Left", "right": "Right", "space": "space",
    **{f"f{i}": f"F{i}" for i in range(1, 25)},
}


def text_to_key_presses(text: str) -> list[tuple[str, str]]:
    """Düz metni US düzeni (mods, xkb_key) çiftlerine çevir; desteklenmeyen
    ilk karakterde hiçbir şey göndermeden hata verir."""
    out: list[tuple[str, str]] = []
    for ch in text:
        if ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            out.append(("", ch))
        elif "A" <= ch <= "Z":
            out.append(("SHIFT", ch.lower()))
        elif ch in _PLAIN_SYM:
            out.append(("", _PLAIN_SYM[ch]))
        elif ch in _SHIFTED_SYM:
            out.append(("SHIFT", _SHIFTED_SYM[ch]))
        else:
            raise ValueError(
                f"Hyprland arka plan girdisi yalnızca US ASCII, Tab ve Enter destekler: {ch!r}"
            )
    return out


def chord_to_key_press(combo: str) -> tuple[str, str]:
    mods, main = parse_combo(combo)
    mod_map = {"ctrl": "CTRL", "alt": "ALT", "shift": "SHIFT", "super": "SUPER"}
    hmods = [mod_map[m] for m in mods if m in mod_map]
    if len(main) == 1:
        if ("a" <= main <= "z") or ("0" <= main <= "9"):
            return " ".join(hmods), main
        if "A" <= main <= "Z":
            if "SHIFT" not in hmods:
                hmods.append("SHIFT")
            return " ".join(hmods), main.lower()
        if main in _PLAIN_SYM:
            return " ".join(hmods), _PLAIN_SYM[main]
        if main in _SHIFTED_SYM:
            if "SHIFT" not in hmods:
                hmods.append("SHIFT")
            return " ".join(hmods), _SHIFTED_SYM[main]
        raise ValueError(f"Hyprland send_key_state desteklemiyor: {combo!r}")
    key = _KEY_NAMES.get(main)
    if key is None:
        raise ValueError(f"Hyprland send_key_state bilinmeyen tuş: {combo!r}")
    return " ".join(hmods), key


def hypr_socket_path() -> Optional[str]:
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    rt = os.environ.get("XDG_RUNTIME_DIR")
    if not sig or not rt:
        return None
    for base in (os.path.join(rt, "hypr", sig), f"/tmp/hypr/{sig}"):
        p = os.path.join(base, ".socket.sock")
        if os.path.exists(p):
            return p
    return None


def send_key_state(address: str, presses: list[tuple[str, str]],
                   socket_path: Optional[str] = None,
                   sender=None) -> int:
    """Hyprland .socket.sock'a 64'lük [[BATCH]] gruplarıyla sendkeystate gönder.
    İletilen tuş sayısını döndürür; kısmi hatada sayıyı bildirir."""
    if not presses:
        return 0
    addr = address if address.startswith("address:") else f"address:{address}"
    sock = socket_path or hypr_socket_path()
    if sender is None and not sock:
        raise RuntimeError("Hyprland kontrol soketi (.socket.sock) bulunamadı")

    def _raw_send(payload: str) -> str:
        if sender is not None:
            return sender(payload)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(3.0)
        try:
            s.connect(sock)
            s.sendall(payload.encode("utf-8"))
            chunks = []
            while True:
                data = s.recv(65536)
                if not data:
                    break
                chunks.append(data)
            return b"".join(chunks).decode("utf-8", errors="replace")
        finally:
            s.close()

    sent = 0
    for i in range(0, len(presses), 64):
        chunk = presses[i:i + 64]
        cmds = []
        for mods, key in chunk:
            cmds.append(f"dispatch sendkeystate {mods},{key},down,{addr}")
            cmds.append(f"dispatch sendkeystate {mods},{key},up,{addr}")
        batch = "[[BATCH]]" + ";".join(cmds)
        reply = _raw_send(batch)
        parts = [p.strip() for p in reply.split("\n\n\n") if p.strip()]
        # Her basış down+up iki komut; tamamı 'ok' olmalı
        if len(parts) < len(cmds) or any(p != "ok" for p in parts[:len(cmds)]):
            confirmed = sum(1 for k in range(len(chunk))
                            if 2 * k + 1 < len(parts) and parts[2 * k] == "ok" and parts[2 * k + 1] == "ok")
            raise RuntimeError(
                f"Hyprland send_key_state kısmen başarısız (onaylanan: {sent + confirmed}/{len(presses)}): {reply!r}"
            )
        sent += len(chunk)
    return sent


def capture_window_grim(stable_id: str, out_path: str, settle_tries: int = 8) -> str:
    """`grim -T <stable_id>` ile odaklanmamış pencereyi yakala (gizli çalışma alanı durulana dek)."""
    if not shutil.which("grim"):
        raise RuntimeError("grim bulunamadı")
    prev: Optional[bytes] = None
    for idx in range(max(1, settle_tries)):
        r = subprocess.run(["grim", "-T", str(stable_id), out_path],
                           capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            raise RuntimeError(f"grim -T başarısız: {r.stderr.strip()}")
        with open(out_path, "rb") as f:
            cur = f.read()
        if prev is not None and cur == prev:
            return "settled"
        prev = cur
        if idx + 1 < settle_tries:
            time.sleep(0.15)
    return "captured"
