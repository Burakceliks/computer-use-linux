"""Masaüstünde ZATEN AÇIK olan terminaller — listele, ekranını oku, yaz.

TUI backend'i (tui.py) Computer Use Linux'un kendi açtığı tmux oturumlarını yönetir.
Bu modül ise kullanıcının kendi terminallerini hedefler: Konsole sekmeleri
(D-Bus), tmux bölmeleri, kitty (`kitty @` / `kitten @`), wezterm (`wezterm cli`)
ve GNU screen. Ayrıca pencere listesindeki terminal pencerelerini `/proc`
üzerinden TTY ve ön plan süreci bilgisiyle zenginleştirir.

Referans biçimi:
    konsole:<pid>:<oturum>     ör. konsole:7891:2
    tmux:<oturum>:<pencere>.<bölme>
    kitty:<pencere_id>         veya kitty:<pencere_id>@<soket>
    wezterm:<bölme_id>
    screen:<oturum>

kitty/wezterm/screen kanalları ve pencere TTY zenginleştirme mantığı
agent-sh/computer-use-linux (MIT) projesinden uyarlanmıştır.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from typing import Optional

from .platforms.base import Terminal, home_short, term_payload

_KONSOLE_SVC = re.compile(r"^org\.kde\.konsole-(\d+)$")


def _proc_name(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/comm") as f:
            return f.read().strip()
    except OSError:
        pass
    try:  # /proc olmayan sistemler (macOS, BSD)
        r = subprocess.run(["ps", "-o", "comm=", "-p", str(int(pid))],
                           capture_output=True, text=True, timeout=3)
        return os.path.basename(r.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def _proc_cwd(pid: int) -> str:
    try:
        return home_short(os.readlink(f"/proc/{pid}/cwd"))
    except OSError:
        return ""


# ------------------------------------------------------------------ Konsole
def _bus():
    from ._dbus import session_bus
    return session_bus()


def _konsole_services(bus) -> list[tuple[str, int]]:
    import dbus
    names = dbus.Interface(bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus"),
                           "org.freedesktop.DBus").ListNames()
    out = []
    for n in names:
        m = _KONSOLE_SVC.match(str(n))
        if m:
            out.append((str(n), int(m.group(1))))
    return sorted(out, key=lambda x: x[1])


def _konsole_session_ids(bus, service: str) -> list[int]:
    import dbus
    import xml.etree.ElementTree as ET
    xml = dbus.Interface(bus.get_object(service, "/Sessions"),
                         "org.freedesktop.DBus.Introspectable").Introspect()
    return sorted(int(n.get("name")) for n in ET.fromstring(str(xml)).findall("node")
                  if str(n.get("name", "")).isdigit())


def _konsole_session(bus, service: str, sid: int):
    import dbus
    return dbus.Interface(bus.get_object(service, f"/Sessions/{sid}"),
                          "org.kde.konsole.Session")


def _konsole_list() -> list[Terminal]:
    try:
        bus = _bus()
        services = _konsole_services(bus)
    except Exception:
        return []
    out = []
    for service, kpid in services:
        try:
            sids = _konsole_session_ids(bus, service)
        except Exception:
            continue
        for sid in sids:
            try:
                s = _konsole_session(bus, service, sid)
                fg = int(s.foregroundProcessId())
                shell = int(s.processId())
                title = str(s.title(1)) or str(s.title(0))
            except Exception:
                continue
            out.append(Terminal(ref=f"konsole:{kpid}:{sid}", title=title,
                                program=_proc_name(fg) or _proc_name(shell),
                                cwd=_proc_cwd(fg) or _proc_cwd(shell),
                                kind="konsole", pid=fg or shell))
    return out


# --------------------------------------------------------------------- tmux
def _tmux(*args: str) -> Optional[str]:
    if not shutil.which("tmux"):
        return None
    try:
        r = subprocess.run(["tmux", *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def tmux_list() -> list[Terminal]:
    """Tüm tmux bölmeleri (kullanıcınınkiler dahil) — her POSIX sistemde."""
    raw = _tmux("list-panes", "-a", "-F",
                "#{session_name}:#{window_index}.#{pane_index}\t#{pane_title}\t"
                "#{pane_current_command}\t#{pane_current_path}\t#{pane_pid}")
    out = []
    for line in (raw or "").splitlines():
        target, title, cmd, path, pid = (line.split("\t") + [""] * 5)[:5]
        out.append(Terminal(ref=f"tmux:{target}", title=title, program=cmd,
                            cwd=home_short(path), kind="tmux",
                            pid=int(pid) if pid.isdigit() else None))
    return out


# -------------------------------------------------------------------- kitty
def _kitty_cmd() -> Optional[list[str]]:
    if shutil.which("kitten"):
        return ["kitten", "@"]
    if shutil.which("kitty"):
        return ["kitty", "@"]
    return None


def _kitty_sockets() -> list[str]:
    socks: list[str] = []
    env_sock = os.environ.get("KITTY_LISTEN_ON", "").strip()
    if env_sock:
        socks.append(env_sock)
    uid = os.getuid() if hasattr(os, "getuid") else None
    dirs = [d for d in (os.environ.get("XDG_RUNTIME_DIR"), "/tmp") if d and os.path.isdir(d)]
    for d in dirs:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for nm in names:
            if not nm.startswith("kitty"):
                continue
            p = os.path.join(d, nm)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if stat.S_ISSOCK(st.st_mode) and (uid is None or st.st_uid == uid):
                uri = f"unix:{p}"
                if uri not in socks:
                    socks.append(uri)
    return socks


def _run_kitty(sock: Optional[str], args: list[str], stdin_data: Optional[str] = None) -> Optional[str]:
    base = _kitty_cmd()
    if base is None:
        return None
    cmd = [*base]
    if sock:
        cmd += ["--to", sock]
    cmd += args
    try:
        r = subprocess.run(cmd, input=stdin_data, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def kitty_list() -> list[Terminal]:
    if _kitty_cmd() is None:
        return []
    socks = _kitty_sockets()
    if not socks:
        return []
    out: list[Terminal] = []
    multi = len(socks) > 1
    for sock in socks:
        raw = _run_kitty(sock, ["ls"])
        if not raw:
            continue
        try:
            os_wins = json.loads(raw)
        except ValueError:
            continue
        for osw in os_wins or []:
            for tab in osw.get("tabs") or []:
                for win in tab.get("windows") or []:
                    wid = win.get("id")
                    if wid is None:
                        continue
                    fg = (win.get("foreground_processes") or [{}])[0]
                    cmd_parts = fg.get("cmdline") or []
                    prog = os.path.basename(cmd_parts[0]) if cmd_parts else ""
                    pid = fg.get("pid") or win.get("pid")
                    cwd = home_short(str(fg.get("cwd") or win.get("cwd") or ""))
                    ref = f"kitty:{wid}@{sock}" if multi else f"kitty:{wid}"
                    out.append(Terminal(
                        ref=ref,
                        title=str(win.get("title") or tab.get("title") or ""),
                        program=prog,
                        cwd=cwd,
                        kind="kitty",
                        pid=int(pid) if pid is not None else None,
                    ))
    return out


def _parse_kitty_target(rest: str) -> tuple[str, Optional[str]]:
    if "@" in rest:
        wid, sock = rest.split("@", 1)
        return wid, sock or None
    env_sock = os.environ.get("KITTY_LISTEN_ON", "").strip()
    if env_sock:
        return rest, env_sock
    socks = _kitty_sockets()
    return rest, (socks[0] if socks else None)


def kitty_read(rest: str, history: int = 0) -> str:
    wid, sock = _parse_kitty_target(rest)
    args = ["get-text", "--match", f"id:{wid}"]
    if history > 0:
        args += ["--extent", "all"]
    text = _run_kitty(sock, args)
    if text is None:
        raise RuntimeError(f"kitty penceresi okunamadı: {rest}")
    lines = text.rstrip().splitlines()
    if history > 0 and len(lines) > history + 60:
        lines = lines[-(history + 60):]
    return "\n".join(lines).rstrip()


def kitty_send(rest: str, payload: str) -> None:
    wid, sock = _parse_kitty_target(rest)
    if _run_kitty(sock, ["send-text", "--match", f"id:{wid}", "--stdin"], stdin_data=payload) is None:
        raise RuntimeError(f"kitty penceresine yazılamadı: {rest}")


# ------------------------------------------------------------------ wezterm
def _wezterm(*args: str, stdin_data: Optional[str] = None) -> Optional[str]:
    if not shutil.which("wezterm"):
        return None
    try:
        r = subprocess.run(["wezterm", "cli", *args], input=stdin_data,
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def wezterm_list() -> list[Terminal]:
    raw = _wezterm("list", "--format", "json")
    if not raw:
        return []
    try:
        panes = json.loads(raw)
    except ValueError:
        return []
    out: list[Terminal] = []
    for p in panes or []:
        pid = p.get("pane_id")
        if pid is None:
            continue
        cwd_raw = str(p.get("cwd") or "")
        if cwd_raw.startswith("file://"):
            from urllib.parse import unquote, urlparse
            cwd_raw = unquote(urlparse(cwd_raw).path)
        tty = str(p.get("tty_name") or "")
        prog = ""
        if tty:
            info = _foreground_on_tty(tty)
            if info:
                prog = info.get("program", "")
        out.append(Terminal(
            ref=f"wezterm:{pid}",
            title=str(p.get("title") or ""),
            program=prog,
            cwd=home_short(cwd_raw),
            kind="wezterm",
            pid=None,
        ))
    return out


def wezterm_read(pane_id: str, history: int = 0) -> str:
    args = ["get-text", "--pane-id", str(pane_id)]
    if history > 0:
        args += ["--start-line", f"-{int(history)}"]
    txt = _wezterm(*args)
    if txt is None:
        raise RuntimeError(f"wezterm bölmesi okunamadı: {pane_id}")
    return txt.rstrip()


def wezterm_send(pane_id: str, payload: str) -> None:
    if _wezterm("send-text", "--pane-id", str(pane_id), "--no-paste", stdin_data=payload) is None:
        raise RuntimeError(f"wezterm bölmesine yazılamadı: {pane_id}")


# ------------------------------------------------------------------- screen
_SCREEN_LINE = re.compile(r"^\s*([^\s]+)\s+\([^)]+\)")


def screen_list() -> list[Terminal]:
    if not shutil.which("screen"):
        return []
    try:
        r = subprocess.run(["screen", "-ls"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out: list[Terminal] = []
    for line in (r.stdout or "").splitlines():
        m = _SCREEN_LINE.match(line)
        if not m:
            continue
        sess = m.group(1)
        pid_part = sess.split(".", 1)[0]
        out.append(Terminal(
            ref=f"screen:{sess}",
            title=sess,
            program="screen",
            cwd="",
            kind="screen",
            pid=int(pid_part) if pid_part.isdigit() else None,
        ))
    return out


def screen_read(session: str, history: int = 0) -> str:
    if not shutil.which("screen"):
        raise RuntimeError("screen komutu bulunamadı")
    fd, path = tempfile.mkstemp(prefix="cul-screen-", suffix=".txt")
    os.close(fd)
    os.chmod(path, 0o600)
    try:
        args = ["screen", "-S", session, "-X", "hardcopy"]
        if history > 0:
            args.append("-h")
        args.append(path)
        r = subprocess.run(args, capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            raise RuntimeError(f"screen okunamadı: {session}")
        with open(path, encoding="utf-8", errors="replace") as f:
            txt = f.read().rstrip()
        if history > 0:
            lines = txt.splitlines()
            return "\n".join(lines[-(history + 60):]).rstrip()
        return txt
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def screen_send(session: str, payload: str) -> None:
    if not shutil.which("screen"):
        raise RuntimeError("screen komutu bulunamadı")
    fd, path = tempfile.mkstemp(prefix="cul-screen-in-", suffix=".txt")
    try:
        os.chmod(path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        r1 = subprocess.run(["screen", "-S", session, "-X", "readreg", "_", path],
                            capture_output=True, text=True, timeout=5)
        if r1.returncode != 0:
            raise RuntimeError(f"screen yazmacına yüklenemedi: {session}")
        r2 = subprocess.run(["screen", "-S", session, "-X", "paste", "_"],
                            capture_output=True, text=True, timeout=5)
        if r2.returncode != 0:
            raise RuntimeError(f"screen oturumuna yapıştırılamadı: {session}")
    finally:
        try:
            # Gizli kalmasın diye '_' yazmacını temizle
            subprocess.run(["screen", "-S", session, "-X", "readreg", "_", "/dev/null"],
                           capture_output=True, timeout=3)
        except Exception:
            pass
        try:
            os.unlink(path)
        except OSError:
            pass


# -------------------------------------------------------------------- genel
_SUPPORTED_KINDS = ("konsole", "tmux", "kitty", "wezterm", "screen")


def list_terminals() -> list[Terminal]:
    return _konsole_list() + tmux_list() + kitty_list() + wezterm_list() + screen_list()


def _parse(ref: str) -> tuple[str, str]:
    kind, _, rest = ref.partition(":")
    if kind not in _SUPPORTED_KINDS or not rest:
        raise ValueError(f"geçersiz terminal ref: {ref!r} (konsole/tmux/kitty/wezterm/screen)")
    return kind, rest


def history_supported(ref: str) -> bool:
    # Konsole D-Bus yalnızca görünen ekranı verir (negatif ofsetler boş döner).
    return _parse(ref)[0] in ("tmux", "kitty", "wezterm", "screen")


def read(ref: str, history: int = 0) -> str:
    """Terminalin görünen ekranını metin olarak döndür.

    history > 0 ise (Konsole hariç) ekranın üstündeki geçmişten o kadar satır
    da eklenir; Konsole'da yok sayılır — bkz. history_supported().
    """
    kind, rest = _parse(ref)
    if kind == "konsole":
        kpid, _, sid = rest.partition(":")
        s = _konsole_session(_bus(), f"org.kde.konsole-{kpid}", int(sid))
        return str(s.getAllDisplayedText(True)).rstrip()
    if kind == "tmux":
        return tmux_read(rest, history)
    if kind == "kitty":
        return kitty_read(rest, history)
    if kind == "wezterm":
        return wezterm_read(rest, history)
    return screen_read(rest, history)


def _exact(target: str) -> str:
    """'oturum:0.1' → '=oturum:0.1': tmux oturum adını önek olarak da eşler
    ('api' → 'api2'); '=' yalnızca tam adı kabul eder."""
    return target if target.startswith("=") or ":" not in target else "=" + target


def tmux_read(target: str, history: int = 0) -> str:
    """tmux bölmesinin ekranı (+ isteğe bağlı geçmiş). target: OTURUM:P.B"""
    rest = target
    args = ["capture-pane", "-p", "-J", "-t", _exact(rest)]
    if history > 0:
        args += ["-S", f"-{int(history)}"]
    text = _tmux(*args)
    if text is None:
        raise RuntimeError(f"tmux bölmesi okunamadı: {rest}")
    return text.rstrip()


def send(ref: str, text: str = "", enter: bool = False, keys: Optional[list[str]] = None) -> None:
    """Terminale metin ve/veya tuş gönder (klavyeden yazılmış gibi)."""
    payload = term_payload(text, enter, keys)
    kind, rest = _parse(ref)
    if kind == "konsole":
        kpid, _, sid = rest.partition(":")
        _konsole_session(_bus(), f"org.kde.konsole-{kpid}", int(sid)).sendText(payload)
        return
    if kind == "tmux":
        tmux_send(rest, payload)
        return
    if kind == "kitty":
        kitty_send(rest, payload)
        return
    if kind == "wezterm":
        wezterm_send(rest, payload)
        return
    screen_send(rest, payload)


def tmux_send(target: str, payload: str) -> None:
    """Ham baytları tmux bölmesine yaz (klavyeden yazılmış gibi)."""
    # -- : '-' ile başlayan metin (ör. "-la") bayrak sanılmasın
    if _tmux("send-keys", "-t", _exact(target), "-l", "--", payload) is None:
        raise RuntimeError(f"tmux bölmesine yazılamadı: {target}")


# ---------------------------------------------- terminal penceresi TTY zenginleştirme
_TERMINAL_APP_HINTS = (
    "konsole", "kitty", "wezterm", "alacritty", "foot", "ghostty",
    "gnome-terminal", "ptyxis", "xterm", "tilix", "terminator",
    "xfce4-terminal", "mate-terminal", "urxvt",
)


def _decode_pts(tty_nr: int) -> Optional[str]:
    if tty_nr <= 0:
        return None
    major = ((tty_nr >> 8) & 0xFFF) | ((tty_nr >> 32) & ~0xFFF)
    minor = (tty_nr & 0xFF) | ((tty_nr >> 12) & 0xFFFFFF00)
    if 136 <= major <= 143:
        return f"/dev/pts/{minor}"
    return None


def _read_proc_table() -> list[dict]:
    if not os.path.isdir("/proc"):
        return []
    procs: list[dict] = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
                st = f.read()
            lp = st.find("(")
            rp = st.rfind(")")
            if lp < 0 or rp <= lp:
                continue
            comm = st[lp + 1:rp]
            fields = st[rp + 2:].split()
            if len(fields) < 20:
                continue
            ppid = int(fields[1])
            pgrp = int(fields[2])
            tty_nr = int(fields[4])
            tpgid = int(fields[5])
            start_ticks = int(fields[19])
        except (OSError, ValueError, IndexError):
            continue
        procs.append({
            "pid": pid, "ppid": ppid, "pgrp": pgrp, "tpgid": tpgid,
            "tty": _decode_pts(tty_nr), "start": start_ticks, "comm": comm,
        })
    return procs


def _foreground_on_tty(tty: str, procs: Optional[list[dict]] = None) -> Optional[dict]:
    table = procs if procs is not None else _read_proc_table()
    on_tty = [p for p in table if p.get("tty") == tty]
    if not on_tty:
        return None
    fg = [p for p in on_tty if p.get("tpgid", -1) > 0 and p.get("pgrp") == p.get("tpgid")]
    pick = max(fg or on_tty, key=lambda p: (p.get("start", 0), p["pid"]))
    return {"pid": pick["pid"], "program": pick["comm"], "cwd": _proc_cwd(pick["pid"])}


def _looks_like_terminal(win) -> bool:
    app = (getattr(win, "app", "") or "").lower()
    return any(h in app for h in _TERMINAL_APP_HINTS)


def enrich_terminal_windows(windows: list, procs: Optional[list[dict]] = None) -> None:
    """Açık terminal pencerelerine controlling TTY ve ön plan süreci bilgisi ekle."""
    term_idxs: dict[int, list[int]] = {}
    for i, w in enumerate(windows):
        if getattr(w, "pid", None) and _looks_like_terminal(w):
            term_idxs.setdefault(int(w.pid), []).append(i)
    if not term_idxs:
        return
    table = procs if procs is not None else _read_proc_table()
    if not table:
        return
    by_pid = {p["pid"]: p for p in table}
    children: dict[int, list[dict]] = {}
    for p in table:
        children.setdefault(p["ppid"], []).append(p)

    for root_pid, idxs in term_idxs.items():
        desc: list[dict] = []
        queue = list(children.get(root_pid, []))
        seen = {root_pid}
        while queue:
            cur = queue.pop(0)
            if cur["pid"] in seen:
                continue
            seen.add(cur["pid"])
            desc.append(cur)
            queue.extend(children.get(cur["pid"], []))
        by_tty: dict[str, list[dict]] = {}
        for p in desc:
            if p.get("tty"):
                by_tty.setdefault(p["tty"], []).append(p)
        if not by_tty:
            continue
        sessions = []
        for tty, tprocs in by_tty.items():
            oldest = min(tprocs, key=lambda p: (p.get("start", 0), p["pid"]))
            fg = [p for p in tprocs if p.get("tpgid", -1) > 0 and p.get("pgrp") == p.get("tpgid")]
            active = max(fg or tprocs, key=lambda p: (p.get("start", 0), p["pid"]))
            sessions.append({
                "tty": tty,
                "start": oldest.get("start", 0),
                "pid": active["pid"],
                "program": active["comm"] or by_pid.get(oldest["pid"], {}).get("comm", ""),
                "cwd": _proc_cwd(active["pid"]),
            })
        if len(idxs) != len(sessions):
            continue
        idxs_sorted = sorted(idxs, key=lambda i: str(windows[i].id))
        sessions.sort(key=lambda s: s["start"])
        conf = "high" if len(idxs_sorted) == 1 else "heuristic"
        for i, sess in zip(idxs_sorted, sessions):
            windows[i].terminal = {
                "tty": sess["tty"],
                "pid": sess["pid"],
                "program": sess["program"],
                "cwd": sess["cwd"],
                "confidence": conf,
            }
