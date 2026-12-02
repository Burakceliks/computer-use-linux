"""Chrome / Chromium / Electron arka plan girdi köprüsü (CDP DevTools).

Odak çalmadan, kullanıcının penceresini öne getirmeden belirli bir tarayıcı
sekmesine metin (`Input.insertText` + geri okuma) ve tuş (`Input.dispatchKeyEvent`)
gönderir. Yalnızca `127.0.0.1` üzerindeki aynı kullanıcıya ait dinleyicilere
bağlanır; yeni tarayıcı başlatmaz.

Tasarım ve güvenlik kontrolleri agent-sh/computer-use-linux (MIT, src/devtools.rs)
projesinden uyarlanmıştır.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import secrets
import socket
import struct
from typing import Optional
from urllib.parse import urlparse

from .platforms.base import parse_combo


def configured_port() -> int:
    """CUL_DEVTOOLS veya COMPUTER_USE_LINUX_DEVTOOLS üzerinden portu oku."""
    raw = (os.environ.get("CUL_DEVTOOLS")
           or os.environ.get("COMPUTER_USE_LINUX_DEVTOOLS") or "").strip()
    if not raw:
        raise RuntimeError(
            "DevTools portu ayarlı değil — CUL_DEVTOOLS=<port|DevToolsActivePort> tanımlayın"
        )
    if raw.isdigit():
        port = int(raw)
        if not 1 <= port <= 65535:
            raise ValueError(f"geçersiz DevTools portu: {port}")
        return port
    if not os.path.isabs(raw) or not os.path.isfile(raw):
        raise ValueError(f"DevToolsActivePort dosyası bulunamadı: {raw}")
    with open(raw, encoding="utf-8", errors="replace") as f:
        first = (f.readline() or "").strip()
    if not first.isdigit():
        raise ValueError(f"geçersiz DevToolsActivePort içeriği: {first!r}")
    port = int(first)
    if not 1 <= port <= 65535:
        raise ValueError(f"geçersiz DevTools portu: {port}")
    return port


def loopback_listener_uids(table_text: str, port: int, ipv6: bool = False) -> list[int]:
    """Linux /proc/net/tcp(|6) satırlarından 127.0.0.1 / ::1 dinleyicilerinin UID listesi."""
    want_addrs = (
        {"00000000000000000000000001000000", "0000000000000000FFFF00000100007F",
         "00000000000000000000000000000000"}
        if ipv6 else {"0100007F", "00000000"}
    )
    want_port = f"{port:04X}"
    uids: list[int] = []
    for line in table_text.splitlines()[1:]:
        cols = line.split()
        if len(cols) < 8:
            continue
        local, st, uid = cols[1], cols[3], cols[7]
        if st != "0A" or ":" not in local:   # 0A = TCP_LISTEN
            continue
        addr_hex, port_hex = local.rsplit(":", 1)
        if port_hex.upper() == want_port and addr_hex.upper() in want_addrs and uid.isdigit():
            uids.append(int(uid))
    return uids


def verify_listener_owner(port: int, tcp4_text: Optional[str] = None,
                          tcp6_text: Optional[str] = None) -> None:
    """DevTools dinleyicisinin aynı kullanıcıya (os.getuid()) ait olduğunu doğrula."""
    me = os.getuid() if hasattr(os, "getuid") else None
    if me is None:
        return
    uids: list[int] = []
    for path, txt, is6 in (
        ("/proc/net/tcp", tcp4_text, False),
        ("/proc/net/tcp6", tcp6_text, True),
    ):
        if txt is None:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    txt = f.read()
            except OSError:
                continue
        uids.extend(loopback_listener_uids(txt, port, ipv6=is6))
    if not uids:
        raise RuntimeError(f"127.0.0.1:{port} üzerinde DevTools dinleyicisi yok")
    if me not in uids:
        raise PermissionError(f"127.0.0.1:{port} başka bir kullanıcıya ait (uid {uids})")


def list_tabs(port: int, verify_owner: bool = True) -> list[dict]:
    if verify_owner:
        verify_listener_owner(port)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2.5)
    try:
        conn.request("GET", "/json/list")
        resp = conn.getresponse()
        if resp.status != 200:
            raise RuntimeError(f"DevTools HTTP {resp.status}")
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    finally:
        conn.close()
    return [t for t in (data or []) if isinstance(t, dict)]


def select_tab(tabs: list[dict], query: str) -> dict:
    """Sayfa sekmeleri arasında ID, URL veya başlıkla tekil eşleşme bul."""
    pages = [t for t in tabs if t.get("type", "page") == "page"]
    q = (query or "").strip()
    if not q:
        raise ValueError("browser_tab boş")
    for t in pages:
        if t.get("id") == q:
            return t
    ql = q.lower()
    hits = [t for t in pages
            if ql in (t.get("url") or "").lower() or ql in (t.get("title") or "").lower()]
    if not hits:
        raise RuntimeError(f"'{query}' ile eşleşen tarayıcı sekmesi yok")
    if len(hits) > 1:
        names = [f"{h.get('title','')[:40]} ({h.get('id','')})" for h in hits[:5]]
        raise RuntimeError(f"'{query}' birden fazla sekmeyle eşleşiyor: {', '.join(names)}")
    return hits[0]


# ------------------------------------------- minimal RFC 6455 WebSocket istemcisi
class _CDPClient:
    def __init__(self, ws_url: str, timeout: float = 3.0) -> None:
        u = urlparse(ws_url)
        host = u.hostname or "127.0.0.1"
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise PermissionError(f"DevTools yalnızca loopback kabul eder: {host}")
        port = u.port or 9222
        path = u.path + (f"?{u.query}" if u.query else "")
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        req = (
            f"GET {path or '/'} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket el sıkışması tamamlanamadı")
            buf.extend(chunk)
        head, _, rest = bytes(buf).partition(b"\r\n\r\n")
        status_line = head.split(b"\r\n", 1)[0]
        if b"101" not in status_line:
            raise ConnectionError(f"WebSocket reddedildi: {status_line.decode(errors='replace')}")
        want_accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        ).decode("ascii")
        if want_accept.encode() not in head:
            raise ConnectionError("Sec-WebSocket-Accept doğrulanamadı")
        self._rx = bytearray(rest)
        self._next_id = 1

    def _read_exact(self, n: int) -> bytes:
        while len(self._rx) < n:
            chunk = self.sock.recv(max(4096, n - len(self._rx)))
            if not chunk:
                raise ConnectionError("WebSocket bağlantısı kapandı")
            self._rx.extend(chunk)
        out = bytes(self._rx[:n])
        del self._rx[:n]
        return out

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        mask = secrets.token_bytes(4)
        n = len(payload)
        hdr = bytearray([0x80 | (opcode & 0x0F)])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", n))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", n))
        hdr.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(hdr) + masked)

    def _recv_frame(self) -> tuple[int, bytes]:
        while True:
            b1, b2 = self._read_exact(2)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else b""
            data = self._read_exact(length)
            if masked:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if opcode == 0x9:  # ping -> pong
                self._send_frame(0xA, data)
                continue
            if opcode == 0x8:  # close
                raise ConnectionError("WebSocket kapatıldı")
            return opcode, data

    def call(self, method: str, params: Optional[dict] = None) -> dict:
        cid = self._next_id
        self._next_id += 1
        msg = json.dumps({"id": cid, "method": method, "params": params or {}})
        self._send_frame(0x1, msg.encode("utf-8"))
        while True:
            op, data = self._recv_frame()
            if op != 0x1:
                continue
            obj = json.loads(data.decode("utf-8", errors="replace"))
            if obj.get("id") != cid:
                continue
            if "error" in obj:
                raise RuntimeError(f"CDP {method} hatası: {obj['error']}")
            return obj.get("result") or {}

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


_FOCUS_PROBE_JS = r"""(() => {
  let el = document.activeElement;
  if (!el) return {ok: false, reason: "none"};
  let depth = 0;
  while (el && el.tagName === "IFRAME" && depth++ < 8) {
    try {
      const inner = el.contentDocument && el.contentDocument.activeElement;
      if (!inner) break;
      el = inner;
    } catch (_) {
      return {ok: false, reason: "cross-origin"};
    }
  }
  const tag = (el.tagName || "").toLowerCase();
  const isInput = tag === "input" || tag === "textarea";
  const isCE = !!el.isContentEditable;
  if (!isInput && !isCE) return {ok: false, reason: "not-editable", tag};
  const typ = isInput ? String(el.type || "text").toLowerCase() : "contenteditable";
  const secret = tag === "input" && typ === "password";
  if (isInput) {
    return {
      ok: true, kind: tag, secret,
      value: secret ? "" : String(el.value || ""),
      start: typeof el.selectionStart === "number" ? el.selectionStart : 0,
      end: typeof el.selectionEnd === "number" ? el.selectionEnd : 0,
    };
  }
  return {ok: true, kind: "contenteditable", secret: false,
          value: String(el.innerText || ""), start: 0, end: 0};
})()"""


def insert_text(tab_query: str, text: str, port: Optional[int] = None,
                verify_owner: bool = True) -> dict:
    """Sekmedeki odaklı alana arka planda metin yaz + değerini geri doğrula."""
    p = configured_port() if port is None else int(port)
    tab = select_tab(list_tabs(p, verify_owner=verify_owner), tab_query)
    ws_url = tab.get("webSocketDebuggerUrl")
    if not ws_url:
        raise RuntimeError("sekme DevTools WebSocket URL sunmuyor (başka istemci bağlı olabilir)")
    c = _CDPClient(ws_url)
    try:
        try:
            c.call("Emulation.setFocusEmulationEnabled", {"enabled": True})
        except Exception:
            pass
        ev = c.call("Runtime.evaluate", {"expression": _FOCUS_PROBE_JS, "returnByValue": True})
        info = ((ev.get("result") or {}).get("value")) or {}
        if not info.get("ok"):
            reason = info.get("reason")
            if reason == "cross-origin":
                raise PermissionError("farklı kökene (cross-origin) ait iframe içine yazılamaz")
            raise RuntimeError(f"sekmede odaklı düzenlenebilir alan yok ({reason})")
        c.call("Input.insertText", {"text": text})
        if info.get("secret"):
            return {"ok": True, "verified": False, "secret": True, "route": "devtools", "tab": tab.get("id")}
        if info.get("kind") in ("input", "textarea"):
            ev2 = c.call("Runtime.evaluate", {"expression": _FOCUS_PROBE_JS, "returnByValue": True})
            after = ((ev2.get("result") or {}).get("value")) or {}
            before = info.get("value", "")
            s0, s1 = int(info.get("start", 0)), int(info.get("end", 0))
            expected = before[:s0] + text + before[s1:]
            got = after.get("value", "")
            if got != expected:
                raise RuntimeError("CDP insertText sonrası alan değeri beklenenle uyuşmadı")
            return {"ok": True, "verified": True, "secret": False, "route": "devtools", "tab": tab.get("id")}
        return {"ok": True, "verified": False, "secret": False, "route": "devtools", "tab": tab.get("id")}
    finally:
        c.close()


_CDP_KEYS = {
    "enter": ("Enter", "Enter", 13),
    "tab": ("Tab", "Tab", 9),
    "esc": ("Escape", "Escape", 27),
    "backspace": ("Backspace", "Backspace", 8),
    "delete": ("Delete", "Delete", 46),
    "home": ("Home", "Home", 36),
    "end": ("End", "End", 35),
    "pageup": ("PageUp", "PageUp", 33),
    "pagedown": ("PageDown", "PageDown", 34),
    "up": ("ArrowUp", "ArrowUp", 38),
    "down": ("ArrowDown", "ArrowDown", 40),
    "left": ("ArrowLeft", "ArrowLeft", 37),
    "right": ("ArrowRight", "ArrowRight", 39),
    "space": (" ", "Space", 32),
}


def key_events(combo: str) -> list[dict]:
    mods, main = parse_combo(combo)
    mask = 0
    if "alt" in mods:
        mask |= 1
    if "ctrl" in mods:
        mask |= 2
    if "super" in mods:
        mask |= 4
    if "shift" in mods:
        mask |= 8
    if main in _CDP_KEYS:
        key, code, vk = _CDP_KEYS[main]
    elif len(main) == 1:
        ch = main.upper() if ("shift" in mods and main.isalpha()) else main
        key = ch
        if main.isalpha():
            code = f"Key{main.upper()}"
            vk = ord(main.upper())
        elif main.isdigit():
            code = f"Digit{main}"
            vk = ord(main)
        else:
            code = ""
            vk = ord(main)
    else:
        raise ValueError(f"CDP ile desteklenmeyen tuş: {combo!r}")
    down = {"type": "rawKeyDown", "key": key, "windowsVirtualKeyCode": vk, "modifiers": mask}
    up = {"type": "keyUp", "key": key, "windowsVirtualKeyCode": vk, "modifiers": mask}
    if code:
        down["code"] = code
        up["code"] = code
    return [down, up]


def press_key(tab_query: str, combo: str, port: Optional[int] = None,
              verify_owner: bool = True) -> dict:
    p = configured_port() if port is None else int(port)
    tab = select_tab(list_tabs(p, verify_owner=verify_owner), tab_query)
    ws_url = tab.get("webSocketDebuggerUrl")
    if not ws_url:
        raise RuntimeError("sekme DevTools WebSocket URL sunmuyor")
    evs = key_events(combo)
    c = _CDPClient(ws_url)
    try:
        try:
            c.call("Emulation.setFocusEmulationEnabled", {"enabled": True})
        except Exception:
            pass
        for ev in evs:
            c.call("Input.dispatchKeyEvent", ev)
        return {"ok": True, "route": "devtools", "tab": tab.get("id")}
    finally:
        c.close()
