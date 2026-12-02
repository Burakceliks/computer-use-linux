#!/usr/bin/env python3
"""Siteyi tek şablondan iki dilde üretir: /index.html (EN) ve /tr/index.html (TR).

    python3 site/src/build.py

Sayfadaki her sayı ölçülmüş bir değerdir:
  - sürüm               pyproject.toml [project] version (paketin sürümü)
  - MCP aracı           adapters/mcp/server.py içindeki @mcp.tool() sayısı
  - CLI komutu          adapters/cli/computer_use_linux_cli.py içindeki sub.add_parser( sayısı
  - giriş komutu        install.sh'ın ~/bin'e yazdığı sarmalayıcı sayısı
  - yüzey               README.md "What it can do" tablosunun satırları
  - platform            aynı tablonun başlık sütunları (Linux, Windows, macOS);
                        platform matrisindeki kanallar da bu tablodan okunur
  - harness             docs/HARNESSES.md ilk tablosunun satırları
  - test paketi         tests/run_all.sh içindeki run satırları (+ sandbox'takiler)
  - Python satırı       core/ ve adapters/ altındaki .py dosyalarının satır toplamı
  - indirme boyutları   site/download/ altındaki gerçek dosyalar
Bir sayı okunamazsa derleme durur; sayfaya tahmin yazılmaz.

Tek istisna WINE_RESULT: Windows katmanının Wine'daki son uçtan uca koşusu
(tests/wine/run.sh tests/test_windows_wine.py 22 + test_cursor_wine.py 25). Wine kurulumu gerektirdiği
için derlemede çalıştırılamaz; yeni bir koşudan sonra elle güncellenir.
"""
from __future__ import annotations

import datetime
import functools
import html
import hashlib
import json
import os
import re
import sys

SRC = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(SRC)
ROOT = os.path.dirname(SITE)

CONTACT_LABEL = "GitHub Issues"


REPO_URL = "https://github.com/m3lonxd/computer-use-linux"
CONTACT_URL = f"{REPO_URL}/issues"

def read(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


@functools.lru_cache(maxsize=None)
def version() -> str:
    """Paketin sürümü pyproject.toml'dan; __init__.py geride kalmışsa uyarır."""
    ver = re.search(r'^version\s*=\s*"([^"]+)"', read("pyproject.toml"), re.M).group(1)
    m = re.search(r'__version__\s*=\s*"([^"]+)"', read("core/computer_use_linux/__init__.py"))
    if m and m.group(1) != ver:
        print(f"uyarı: pyproject.toml {ver}, core/computer_use_linux/__init__.py {m.group(1)}", file=sys.stderr)
    return ver


def size(name: str) -> str:
    n = os.path.getsize(os.path.join(SITE, "download", name))
    return f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / 1048576:.1f} MB"


def md_table_rows(text: str, after: str | None = None) -> list[list[str]]:
    """İlk markdown tablosunun gövde satırları (başlık ve ayraç hariç)."""
    if after:
        text = text[text.index(after):]
    rows, started = [], False
    for line in text.splitlines():
        if line.startswith("|"):
            started = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            rows.append(cells)
        elif started:
            break
    return rows[2:]


# Windows katmanının Wine 10 içindeki son uçtan uca sonucu (bkz. modül notu)
WINE_RESULT = "47/47"

# README "What it can do" tablosu: satır sırası ve platform başlıkları beklenen gibi
# olmalı; değişirse derleme durur (sayfa README'den sessizce ayrışmasın).
README_ROWS = [
    "Every window on screen",
    "Real mouse",
    "Real keyboard",
    "Press a button by name",
    "Launch Electron/Chromium with accessibility on",
    "Open terminals",
    "Its own terminal",
    "Visible agent cursor",
    "Screenshots",
    "Parallel agents",
]
README_PLATFORMS = ["Linux", "Windows", "macOS"]
# README hücrelerindeki İngilizce ifadelerin Türkçesi (ürün adları olduğu gibi kalır)
CELL_TR = [
    ("PipeWire stream", "PipeWire yayını"),
    ("virtual pen", "sanal kalem"),
    ("GNOME ext", "GNOME eklentisi"),
    ("one per monitor", "her monitör ayrı"),
    ("Material Bibata cursors", "Material Bibata imleçleri"),
    ("own daemon", "ayrı daemon"),
    ("console buffer", "konsol tamponu"),
    ("RemoteDesktop portal", "RemoteDesktop portalı"),
    ("clipboard", "pano"),
    ("flag + environment", "bayrak + ortam"),
    ("flag", "bayrak"),
    ("layered window", "katmanlı pencere"),
    ("system arrow", "sistem oku"),
    ("your cursor theme", "imleç teman"),
    ("window", "pencere"),
]


def readme_matrix() -> tuple[list[str], list[tuple[str, list[str]]]]:
    """README "What it can do" tablosu: (platformlar, [(satır adı, [hücreler])])."""
    text = read("README.md")
    text = text[text.index("## What it can do"):]
    lines = []
    for ln in text.splitlines():
        if ln.startswith("|"):
            lines.append(ln)
        elif lines:
            break
    cells = lambda ln: [c.strip() for c in ln.strip().strip("|").split("|")]
    head = cells(lines[0])[1:]
    rows = []
    for ln in lines[2:]:
        c = cells(ln)
        m = re.match(r"\*\*(.+?)\*\*", c[0])
        rows.append((m.group(1) if m else c[0], c[1:]))
    if head != README_PLATFORMS:
        raise SystemExit(f"README platform başlıkları değişti: {head}")
    if [r[0] for r in rows] != README_ROWS:
        raise SystemExit(f"README 'What it can do' satırları değişti: {[r[0] for r in rows]}")
    if any(len(r[1]) != len(head) for r in rows):
        raise SystemExit("README 'What it can do' tablosunda eksik hücre var")
    return head, rows


def cell_text(cell: str, lang: str) -> str:
    if lang == "en":
        if re.search(r"[ıİşŞğĞüÜöÖçÇ]", cell):
            raise SystemExit(f"README hücresinde Türkçe karakter kaldı: {cell}")
        return cell
    for a, b in CELL_TR:
        cell = cell.replace(a, b)
    return cell


def harness_names() -> list[str]:
    return [re.sub(r"\*\*(.+?)\*\*", r"\1", r[0]) for r in md_table_rows(read("docs/HARNESSES.md"))]


def stats() -> dict[str, int]:
    run_all = read("tests/run_all.sh")
    py_lines = 0
    for base in ("core", "adapters"):
        for d, dirs, files in os.walk(os.path.join(ROOT, base)):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            for fn in files:
                if fn.endswith(".py"):
                    with open(os.path.join(d, fn), encoding="utf-8") as f:
                        py_lines += sum(1 for _ in f)
    st = {
        "mcp_tools": len(re.findall(r"^@mcp\.tool\(", read("adapters/mcp/server.py"), re.M)),
        "cli_cmds": len(re.findall(r"\bsub\.add_parser\(", read("adapters/cli/computer_use_linux_cli.py"))),
        "entry_cmds": len(re.findall(r'^cat > "\$BIN/', read("install.sh"), re.M)),
        "surfaces": len(md_table_rows(read("README.md"), after="## What it can do")),
        "platforms": len(readme_matrix()[0]),
        "harnesses": len(harness_names()),
        "suites": len(re.findall(r'^run "', run_all, re.M)),
        "sandbox_suites": len(re.findall(r'^run ".*tests/(?:sway_|gnome_)?sandbox\.sh', run_all, re.M)),
        "py_lines": py_lines,
    }
    for k, v in st.items():
        if v <= 0:
            raise SystemExit(f"sayı okunamadı: {k} = {v}")
    return st


# Replay: komut ve çıktılar CLI'ın gerçek biçimindedir (dil bağımsız);
# yalnızca açıklamalar çevrilir.
REPLAY_CAPTIONS = {
    "en": [
        "The agent asks what is on screen: every window with its ref, every terminal with the program in it.",
        "It reads another agent's terminal. Konsole hands over the visible text; no screenshot, no focus change.",
        "It answers in that terminal as if typed on its keyboard. The window never had to come forward.",
        "It finds the switch by its name and presses it through accessibility. The mouse does not move.",
        "The player publishes no controls, so it looks: a screenshot of that window, then a click on the pixel it saw. Your pointer goes back where it was.",
    ],
    "tr": [
        "Ajan ekranda ne olduğunu sorar: ref'iyle her pencere, içinde çalışan programla her terminal.",
        "Başka bir ajanın terminalini okur. Konsole görünen metni verir; ekran görüntüsü yok, odak değişmez.",
        "O terminale, klavyesinden yazılmış gibi cevap verir. Pencerenin öne gelmesi gerekmedi.",
        "Anahtarı adıyla bulur ve erişilebilirlik üzerinden basar. Fare hiç oynamaz.",
        "Oynatıcı kontrollerini yayınlamıyor; ajan bakar: o pencerenin ekran görüntüsü, sonra gördüğü piksele tık. İmleciniz yerine döner.",
    ],
}

# Ajanın diğer terminale yazdığı cevap (replay 3. bölüm)
TERM_MSG = {"en": "Fix both, then rerun the suite",
            "tr": "İkisini düzelt, sonra testleri tekrar çalıştır"}

# HARNESSES.md'deki genel (ürün adı olmayan) satırların görünen adları.
# Bilinmeyen bir satır ürün adı sayılır ve " / " ile bölünür.
HARNESS_GENERIC = {
    "Custom / proxied CLI": {"en": "your own CLI", "tr": "kendi CLI'ın"},
    "HTTP-based remote agent": {"en": "remote agents over HTTP", "tr": "HTTP ile uzak ajanlar"},
    "Model without tool calling": {"en": "models without tool calling", "tr": "tool calling'i olmayan modeller"},
    "Vision model": {"en": "vision models", "tr": "görsel modeller"},
    "Headless server (no GUI)": {"en": "headless servers", "tr": "ekransız sunucular"},
}

S = {
    "en": {
        "title": "Computer Use Linux — let your AI agent use the desktop",
        "description": "Shell commands that let an AI agent see and use the desktop on Linux, Windows and macOS: every window, a real mouse and keyboard, controls by name, and the terminals already open on screen.",
        "skip": "Skip to content",
        "nav_label": "Sections", "nav_how": "How it works", "nav_replay": "Replay",
        "nav_compare": "Compare", "nav_roadmap": "Roadmap", "nav_install": "Install",
        "nav_platforms": "Platforms",
        "theme_label": "Switch light / dark",
        "eyebrow": "Desktop control for AI agents · Linux · Windows · macOS",
        "h1a": "Your agent can run commands.",
        "h1b": "Now it can use the screen.",
        "lede": "Your AI agent sees every window and uses a real mouse and keyboard. Linux first, Windows and macOS too.",
        "cta_download": "Download", "cta_see": "See it work",
        "copy": "Copy", "copied": "Copied",
        "hero_meta": "MIT · Linux · Windows · macOS (preview) · Python 3.9+",
        "mq_label": "Setups documented for",

        "prob_kicker": "The problem",
        "prob_h": "Agents live in the terminal. Your work lives on the screen.",
        "prob_p": "Coding agents edit files and run builds. The moment a task needs a settings dialog, a running app or another terminal, they stop and hand it back to you. The usual ways around that each break somewhere.",
        "breaks": "Where it breaks:",
        "pa1_t": "Screenshot every step",
        "pa1_d": "The model looks at the whole screen, guesses coordinates, clicks, then takes another screenshot to see what happened.",
        "pa1_b": "every step is a vision call, so it is slow and costly, and a few pixels off is a wrong click. Text already on screen is read back from an image.",
        "pa2_t": "An integration per app",
        "pa2_d": "APIs, SDKs and browser drivers are exact, but each one covers a single program and has to be built and maintained.",
        "pa2_b": "desktop apps without an API, and the terminals already open on screen, stay out of reach.",
        "pa3_t": "X11 automation scripts",
        "pa3_d": "xdotool and similar tools were made for X11, where any client could read and type into any window.",
        "pa3_b": "Wayland closed that door. The usual workaround, ydotool, writes to <code>/dev/uinput</code>, which needs root or a udev rule.",
        "prob_close": "Computer Use Linux takes the most direct channel the desktop already offers, and falls back to pixels only when nothing else is there.",

        "how_kicker": "How it works",
        "how_h": "Structure first. Pixels last.",
        "how_p": "Before it looks at a single pixel, Computer Use Linux asks the desktop what it already knows. Each step down is used only when the one above has nothing to give.",
        "lad1_t": "Ask the window manager",
        "lad1_d": "The window manager lists every window with its title, app, position and focus: KWin, Sway, Hyprland or EWMH on Linux, Win32 on Windows, CGWindowList on macOS. The agent can bring one forward, minimize or close it, including apps that publish nothing else.",
        "lad2_t": "Read the accessibility tree, act by name",
        "lad2_d": "Buttons, switches and fields come with names and roles, through AT-SPI, UI Automation or the macOS accessibility API. The agent presses “Dark” by its name. The mouse does not move, and nothing depends on where the control is drawn.",
        "lad3_t": "Read terminal text directly",
        "lad3_d": "Konsole tabs and tmux panes hand over their text along with the program running in each; Windows consoles, Terminal.app and iTerm2 hand over theirs too. No screenshot, no OCR, no focus change.",
        "lad4_t": "Only then: screenshot and click pixels",
        "lad4_d": "For games, canvas apps and Chromium apps not started through <code>launch</code>. The shot is cropped to one window and scaled for the model; a pixel in that image is mapped back to the screen and clicked through the system's own input: the RemoteDesktop portal, XTEST or Sway IPC, SendInput, CGEvent.",
        "via": "Channel", "model_gets": "Model receives", "gets_text": "text", "gets_image": "one image",
        "lp_structured": "structured", "lp_pixels": "pixels",
        "st_title_set": "Appearance — System Settings", "st_title_player": "Player — Mozilla Firefox",
        "st_run": "Running test suite…", "st_failed": "2 failed · test_login, test_refresh", "st_ask": "Should I fix them? (y/n, or tell me)",
        "st_appearance": "Appearance", "st_colors": "Colors", "st_fonts": "Fonts", "st_icons": "Icons", "st_dark": "Dark", "st_accent": "Accent", "st_apply": "Apply",
        "st_scale": "scale", "st_eq": "screen = origin + image ÷ scale",
        "st_notree": "no tree published", "st_lift": "plain text, no image",
        "arch_h": "One core between any agent and the desktop",
        "arch_p": "Adapters only know the core; the core only talks to channels the desktop already provides. If a backend is missing, the rest keep working and <code>computer-use-linux caps</code> says what is off.",
        "arch_alt": "Architecture: your agent connects through one of four adapters (shell CLI, MCP, HTTP, text loop) to the Computer Use Linux core, which reaches the desktop through the channels each platform already has: KWin, Win32 or CGWindowList for windows; AT-SPI, UI Automation or AX for controls; the RemoteDesktop portal, SendInput or CGEvent for input; Konsole, Windows consoles or Terminal.app for open terminals; tmux, a PTY or cmd.exe for its own shell; grim, GDI or screencapture for screenshots.",
        "arch_agent": "Your agent", "arch_agent_s": "any harness, any model",
        "arch_text": "Text loop", "arch_core": "Core", "arch_desk": "Your desktop",
        "a_win": "Windows", "a_ctl": "Controls by name", "a_in": "Mouse + keyboard",
        "a_term": "Open terminals", "a_sh": "Its own shell", "a_shot": "Screenshots",

        "replay_kicker": "Replay",
        "replay_h": "A session, replayed",
        "replay_note": "Commands and output are in the exact format the CLI prints. The desktop is drawn, so you can see where each command lands.",
        "replay_chapters": "Replay chapters",
        "ch0": "Look", "ch1": "Read a terminal", "ch2": "Answer it", "ch3": "Press by name", "ch4": "Click what it sees",
        "play": "Play", "pause": "Pause", "again": "Play again",

        "reach_kicker": "Reach",
        "reach_h": "What it reaches",
        "reach_note": "The same commands on Linux, Windows and macOS. Each surface takes the most direct channel the system offers (the platform table below names it), and <code>computer-use-linux caps</code> says when one is missing.",
        "th_cmd": "Commands",
        "r_win": "Windows", "r_win_n": "Every window on screen, including apps that publish no accessibility tree.",
        "r_mouse": "Mouse", "r_mouse_n": "Your pointer is put back where it was right after each click.",
        "r_keys": "Keyboard",
        "r_keys_n": "Any language. Text goes in as Unicode; where the channel can't carry a character, it is pasted and your clipboard restored.",
        "r_names": "Controls by name", "r_names_n": "Presses buttons and toggles without moving the mouse at all.",
        "r_launch": "Electron by name", "r_launch_n": "Starts Discord, VS Code or Slack with their tree switched on, so their buttons have names too.",
        "r_terms": "Open terminals", "r_terms_n": "Shows what runs in each one: claude, ssh, vim, a build.",
        "r_shell": "Its own shell", "r_shell_n": "Sessions survive between calls, so it can start something and check on it later.",
        "r_cursor": "Agent cursor", "r_cursor_n": "A second, visible arrow moves to where the agent works: short and nearly straight, so you notice it without watching it drift. Your mouse stays yours: clicks pass through it and focus never moves.",
        "r_shot": "Screen", "r_shot_n": "Crop and scale are remembered, so <code>click X Y --from-shot</code> lands on the right pixel. On Wayland the frame is copied from the screen stream the input service already holds, one stream per monitor, in about 0.1 s. By default you get the monitor of the active window; <code>--region</code> zooms in.",
        "r_par": "Several agents at once", "r_par_n": "Name each agent with <code>--agent</code>: it gets its own background service, its own pointer in its own Material Bibata colour and its own last screenshot. Reading runs in parallel; clicks and keys take turns, and <code>type --window</code> focuses and types in one step so another agent cannot steal the focus in between.",
        "r_caps": "Something missing?", "r_caps_n": "One command reports which channels work on this machine and which packages the rest need.",
        "plat_kicker": "Platforms",
        "plat_h": "Three desktops, one set of commands.",
        "plat_p": "Refs, output and flags are the same everywhere. Underneath, each platform gets its own channel, named in the table. How far each one is tested is stated per environment, not rounded up.",
        "preview": "Preview",
        "os_tested": "Tested",
        "os_linux_s": "KDE Plasma 6, GNOME, X11, Sway, Hyprland",
        "os_win_s": "Built for Windows 10 and 11",
        "os_mac_s": "Quartz events and the accessibility API",
        "tb_real": "Real desktop",
        "tb_xvfb": "Xvfb sandbox",
        "tb_fake": "Fake IPC",
        "tb_none": "Untested",
        "tb_wine": "{{wine_result}} passed",
        "tb_mock": "Mock Quartz",
        "env_mac_n": "Unit tests",
        "env_kde": "Run on a real desktop. Input tests run in a sandbox with its own D-Bus, a virtual KWin, portal and PipeWire.",
        "env_x11": "End-to-end suite on a headless X server: XTEST input, EWMH windows, screenshots, the CLI.",
        "env_wl": "hyprctl is replaced by a fake; not yet run on a real compositor.",
        "env_sway": "A real Sway 1.10, run headless: windows, clicks and scrolling through Sway IPC, typing with wtype, screenshots with grim.",
        "tb_sway": "Headless Sway",
        "env_gnome": "Verified on a real headless GNOME Shell 48 (Mutter): window list and find/click by name through AT-SPI, mouse and keyboard input, scrolling, screenshots. Input goes through the RemoteDesktop portal (asks once); headless setups can opt into direct Mutter input. Multi-monitor and the interactive portal dialog are not tested yet.",
        "tb_gnome": "Headless GNOME",
        "env_win": "Real Windows Python under Wine, against a real Notepad window and a cmd.exe console. Not yet run on Windows 10 or 11 hardware.",
        "env_win2": "Click by name is untested: Wine's UI Automation has no control tree to walk.",
        "env_mac": "The logic is unit-tested against a fake Quartz library. Not yet run on a real Mac.",
        "env_mac2": "Allow Accessibility and Screen Recording once, in System Settings.",
        "tb_legend": "Solid: a real desktop. Outline: a real display server, run headless or under Wine. Amber: logic checked against fakes. Dashed: not tested.",
        "pm_caption": "The channel each capability uses on Linux, Windows and macOS",
        "pm_cap": "Capability",
        "pm_rows": "Every window on screen|Real mouse|Real keyboard|Press a button by name|Electron and Chromium with their tree on|Open terminals|Its own terminal|Visible agent cursor|Screenshots|Parallel agents",
        "pm_note_gnome": "GNOME: AT-SPI only",
        "pm_note_wine": "not exercised under Wine",
        "pm_dim": "{{surfaces}} surfaces × {{platforms}} platforms",
        "pm_src": "Channels are read from the project README when this page is built.",

        "watch_kicker": "Terminals",
        "watch_h": "Eight agents open? One of them can run the others.",
        "watch_p1": "Every Konsole tab and tmux pane is listed with the program in its foreground, and so are Windows consoles and Terminal.app and iTerm2 windows. An agent can read another agent's screen, answer its question, or stop it with <code>--key C-c</code>.",
        "watch_p2": "None of it needs window focus or your keyboard. You keep working while it does.",
        "watch_cap": "Output in the exact CLI format; terminal names are examples. The last two commands ran in the test sandbox.",

        "pixels_kicker": "Last resort",
        "pixels_h": "When an app has nothing to read, it looks.",
        "pixels_p": "Games, canvas apps and Chromium apps started without <code>computer-use-linux launch</code> publish no controls. Take a screenshot cropped to one window and scaled for the model; it clicks on pixels in that image and Computer Use Linux converts them back to the screen.",
        "diag_title": "A window on a three-monitor desktop is cropped, scaled to 800 by 900, and a point in the image maps back to screen coordinates.",
        "diag_cap": "A three-monitor layout, to scale. One point, two coordinate systems.",

        "cmp_kicker": "Compare",
        "cmp_h": "Where it stands",
        "cmp_p": "Compared with the kinds of tools in use today, not with named products. Each approach has its place; this is how they do on the work Computer Use Linux is built for.",
        "c_shot": "Screenshot-only computer-use agents",
        "c_rpa": "Classic RPA and xdotool scripts",
        "c_api": "Per-app APIs and SDKs",
        "yes": "Yes", "no": "No", "partly": "Partly",
        "cr1": "Presses controls by name, not by coordinates",
        "c1u": "AT-SPI · UI Automation · AX",
        "c1s": "guesses coordinates from the image",
        "c1r": "some RPA tools use selectors; xdotool clicks coordinates",
        "c_inapp": "inside that one app",
        "cr2": "Reads on-screen text without a vision model",
        "c2u": "accessibility tree and terminal text",
        "c2s": "every read is an image",
        "c2r": "depends on the tool",
        "cr3": "Works with apps that publish nothing to read",
        "c3u": "screenshot fallback",
        "c3s": "its main mode",
        "c3r": "blind coordinates",
        "c3a": "needs an API",
        "cr4": "Reads and answers terminals already open",
        "c4u": "Konsole · tmux · Windows consoles · Terminal.app",
        "c4s": "from pixels, when the window is visible",
        "c4r": "can type, cannot read",
        "c4a": "out of scope",
        "cr5": "Runs without root or admin rights, Wayland included",
        "c5u": "Wayland portal; user rights on Windows and macOS",
        "c5s": "depends on setup; often a VM",
        "c5r": "X11 only, or root for /dev/uinput",
        "c5a": "does not touch input",
        "cr6": "Plugs into any agent through a shell command",
        "c6u": "also MCP, HTTP and a text loop",
        "c6s": "usually tied to one model's tool format",
        "c6r": "it is a command too",
        "c6a": "one integration per app",
        "cmp_note": "Categories, not products. “Yes” means the approach does it out of the box; “Partly” means it depends on the tool or the setup.",

        "num_kicker": "Numbers",
        "num_h": "By the numbers",
        "num_note": "Counted from the v{{version}} source every time this page is built. No estimates, no projections.",
        "n_mcp": "MCP tools", "n_cli": "CLI commands",
        "n_ways": "ways to plug in: shell, MCP, HTTP, text loop",
        "n_surf": "desktop surfaces it reaches",
        "n_harn": "harness setups documented",
        "n_tests": "test suites, {{sandbox_suites}} of them in a throwaway desktop",
        "n_loc": "lines of Python, core and adapters",
        "n_root": "root or admin rights needed",

        "why_kicker": "Why now",
        "why_h": "The pieces are in place.",
        "why_p": "No forecast needed. This is where the tools already are.",
        "why1_t": "Agents already work in terminals",
        "why1_d": "Coding agents such as Claude Code, Codex, Aider and Gemini CLI run in a shell. A shell command is the one interface they all share, so that is the interface Computer Use Linux speaks.",
        "why2_t": "MCP became a common tool protocol",
        "why2_d": "Editors and agent clients load tools over MCP. One Computer Use Linux server gives all of them the same desktop tools, with screenshots returned as images.",
        "why3_t": "Linux desktops moved to Wayland",
        "why3_d": "Wayland removed the X11 shortcuts that old automation relied on. The sanctioned way in is the xdg-desktop-portal RemoteDesktop interface, which asks the user once. On Linux, Computer Use Linux is built on it.",

        "rm_kicker": "Roadmap",
        "rm_h": "What exists, what comes next",
        "rm_p": "The left column ships in the download today. The right column is planned, not built.",
        "rm_now": "In v{{version}} today", "rm_next": "Planned",
        "sh1": "KDE Plasma: every window through KWin scripting, mouse and keyboard through the RemoteDesktop portal, approved once",
        "sh2": "X11 (XTEST, EWMH), Sway and Hyprland (their own IPC) behind the same commands; on Sway the mouse needs no extra package",
        "sh3": "Reading and typing into open Konsole tabs and tmux panes",
        "sh4": "{{mcp_tools}} MCP tools, {{cli_cmds}} CLI commands, an HTTP API and a text loop for models without tool calling",
        "sh5": "All {{suites}} test suites: 36 offline headless suites in CI (Python 3.11–3.13) plus isolated Wayland/KWin, Xvfb, headless Sway, headless GNOME, and Wine sandboxes",
        "sh6": "Windows: Win32 windows, Unicode input through SendInput, GDI screenshots, UI Automation, reading and typing into open consoles",
        "sh7": "macOS preview: Quartz input, CGWindowList windows, the accessibility tree, Terminal.app, iTerm2 and tmux",
        "sh8": "A pip package: <code>pip install .[all]</code> on Linux, Windows and macOS",
        "sh9": "Electron and Chromium apps by name: <code>computer-use-linux launch vesktop</code> starts them with their tree switched on",
        "sh10": "A compact tree: hidden items and empty wrappers left out, and every control carries the ref to click it",
        "sh11": "Windows, terminals and the accessibility tree as live MCP resources",
        "sh12": "A user service for the HTTP adapter, with a token file and TLS, to drive another machine",
        "rm2_t": "A real Hyprland, and GNOME beyond headless.",
        "rm2_d": "Run Hyprland on a real compositor instead of fake IPC (it needs a KMS device), and test GNOME with several monitors and the interactive portal dialog.",
        "rm5_t": "Real Windows and Mac hardware.",
        "rm5_d": "Run the suites on Windows 10 and 11 and on a Mac, then drop the preview label.",
        "sh13": "A visible agent cursor on Linux, Windows and macOS that never touches your mouse, from every adapter: MCP, HTTP, CLI",
        "sh14": "Faster on Linux: screenshots from the live PipeWire stream, one stream per monitor (0.1 s instead of 1.6 s), clicks that never wait on the cursor animation",
        "spd_kicker": "Speed",
        "spd_h": "A click takes milliseconds, not a model turn.",
        "spd_p": "Since v0.7 an agent no longer waits seconds between clicks. The slow parts were a fresh process for every command, rereading the whole window before each click, a cursor animation that held the click, and a separate model turn to check every step.",
        "spd1_t": "A warm service",
        "spd1_d": "The first <code>computer-use-linux</code> call starts a background service; later calls reuse its open connections instead of rebuilding them. It restarts itself when the code changes and quits when idle.",
        "spd1_m": "CLI call 120 → 55–70 ms",
        "spd2_t": "No rereading the window",
        "spd2_d": "Before a click only the path to the element is read. If its identity still matches, the rest of the tree is skipped; if anything moved, a full read finds it by identity, never by position.",
        "spd2_m": "ref lookup 18 → 3 ms",
        "spd3_t": "Fewer model turns",
        "spd3_d": "<code>do</code> runs several steps in one call and stops at the first failure. <code>--after</code> reports what changed, new refs included, so checking is not a separate turn. <code>wait</code> polls inside.",
        "spd3_m": "N actions + check = 1 call",
        "spd4_t": "Screenshots in 0.1 s",
        "spd4_d": "The frame is copied from the screen stream that is already open, one stream per monitor, so taking a screenshot no longer goes through the slow portal round trip.",
        "spd4_m": "1.6 s → 0.1 s, three monitors",
        "spd5_t": "Readable on many monitors",
        "spd5_d": "By default only the monitor of the active window is captured, so text stays sharp instead of shrinking three screens into one image. <code>--region</code> zooms in, <code>--screen</code> picks another monitor.",
        "spd5_m": "image scale 0.32 → 0.82",
        "spd6_t": "Agents in parallel",
        "spd6_d": "Give each agent a name with <code>--agent</code>. Each one gets its own service, its own pointer in its own colour and its own last screenshot, so one agent waiting never stalls another.",
        "spd6_m": "the other agent: 4.75 s → 0.2 s",
        "spd_measured": "Measured",
        "spd_cap": "Real output from a GTK test app on Xvfb; the first three numbers come from <code>computer-use-linux bench</code> and <code>CUL_TRACE=1</code> there. The last three were measured on a real KDE Plasma desktop with three monitors.",
        "sh15": "v0.7 speed: a background service for the CLI, a ref fast path, batches with <code>do</code> and <code>cul_batch</code>, <code>--after</code> change reports, <code>wait</code>, <code>click-text</code>, <code>fill</code>, <code>bench</code> and per-step timing",
        "sh16": "v0.8 expansion: background input (KDE/GNOME virtual pen, CDP DevTools, Hyprland key-state), bundled GNOME Shell extension, <code>niri</code>/<code>labwc</code>/<code>i3</code>, <code>kitty</code>/<code>wezterm</code>/<code>screen</code>, MCP <code>ToolAnnotations</code>, <code>.claude-plugin</code> marketplace manifest, AT-SPI hardening &amp; 36 offline CI suites",
        "rm6_t": "Event-driven refresh.",
        "rm6_d": "Listen to accessibility change events so an unchanged window is not read at all, and measure v0.7 on a real KDE desktop.",

        "connect_kicker": "Connect",
        "connect_h": "Plug it into your agent",
        "connect_note": "Same core, four ways in. Pick whatever your harness already speaks.",
        "t_shell": "Shell", "t_text": "Text-only model",
        "p_shell": "Any harness that can run a command: Claude Code, Codex, Aider, opencode, a cron job. Give the agent the skill text and it knows the rest.",
        "p_shell_c": "# paste into your agent's instructions",
        "p_mcp": "{{mcp_tools}} tools over stdio (<code>mcp&gt;=2</code>) for Claude Code, Claude Desktop, Cursor and other MCP clients. Automatically recovers desktop session environment variables (<code>DISPLAY</code>, <code>WAYLAND_DISPLAY</code>, <code>DBUS_SESSION_BUS_ADDRESS</code>) for minimal-env clients with graceful AT-SPI fallback; screenshots return as images and <code>cul_batch</code> runs several steps in one call.",
        "p_http": "For agents on another machine. Listens on localhost by default and refuses any other address without a token.",
        "p_text": "For local models without tool calling. The model writes <code>computer-use-linux</code> lines; the loop runs them and feeds the output back until it writes <code>DONE</code>.",
        "p_text_goal": "Open the calculator, compute 7×8, read the result",

        "trust_kicker": "Safety",
        "trust_h": "What it does to your machine",
        "f1_t": "Asks once", "f1_d": "On Wayland the desktop shows a remote-control dialog the first time; tick <em>Allow restoring</em> and it won't ask again (delete <code>~/.config/computer-use-linux/portal.json</code> to take it back). On macOS you allow Accessibility and Screen Recording once. Windows and X11 don't ask.",
        "f2_t": "Gives your pointer back", "f2_d": "There is one pointer. A click borrows it and puts it back where it was.",
        "f3_t": "No root, no admin", "f3_d": "No <code>/dev/uinput</code>, no driver, no service running as another user. On Windows it runs as you; windows running as administrator stay out of reach unless Computer Use Linux is elevated too.",
        "f4_t": "Closed to the network", "f4_d": "The HTTP adapter will not listen beyond localhost without a token of at least 24 characters. The token can live in a file instead of the command line, and traffic can run over TLS. Requests from a browser are refused, so a web page cannot drive your desktop through localhost.",
        "f5_t": "Tested where it can't hurt you", "f5_d": "Input tests run in a throwaway desktop with its own D-Bus, a virtual KWin, its own portal and PipeWire. X11 runs in Xvfb, Windows in its own Wine prefix on a headless display, plus 36 offline unit/logic suites run in headless CI on Python 3.11–3.13. Permission boundaries are documented in <code>SECURITY.md</code>.",
        "limits_h": "Limits",
        "l1": "Linux: KDE Plasma 6 on Wayland is tested on a real desktop, X11 on a real X server (Xvfb), Sway on a real headless compositor, GNOME Shell 48 on a real headless compositor, and Hyprland/i3/niri/labwc with fake IPC. The bundled GNOME Shell extension (<code>setup-gnome</code>) adds native window management and virtual-pen background input.",
        "l2": "Windows: tested on Wine 10, not yet on real Windows 10 or 11. Wine's UI Automation can't walk the control tree, so click by name is untested there. Windows running as administrator are reachable only when Computer Use Linux runs as administrator too (UIPI).",
        "l3": "macOS: the code is written and its logic tested against a fake Quartz, but it has not yet been verified on a real Mac. It ships as a preview.",
        "l4": "Konsole exposes the visible screen only. For scrollback, run the agent in tmux.",
        "l5": "Electron and Chromium apps publish their tree only when started with <code>--force-renderer-accessibility</code>. <code>computer-use-linux launch</code> adds it, but an app that is already running has to be restarted. Games and canvas apps are driven by screenshot and coordinates.",
        "l6": "On Linux the visible agent cursor needs X11 or XWayland and does not show on Sway without XWayland. The Windows cursor is tested on Wine; the macOS cursor has not yet run on a real Mac.",

        "install_kicker": "Install",
        "install_h": "Install in three steps",
        "install_os_label": "Operating system",
        "s1_t": "Download and unpack",
        "s2_t": "Install the commands",
        "s2_d": "Puts <code>computer-use-linux</code>, <code>computer-use-linux-mcp</code>, <code>computer-use-linux-http</code> and <code>computer-use-linux-agent</code> in <code>~/bin</code>, then lists anything missing.",
        "s3_t": "Grant access once",
        "s3_d": "Turns on the accessibility tree and, on Wayland, opens the desktop's remote-control dialog: tick <em>Allow restoring</em>, press <em>Share</em>. X11 asks nothing.",
        "reqs": "Needs <code>python3-dbus</code> <code>python3-gi</code> <code>xdg-desktop-portal-kde</code> <code>pipewire</code> <code>wl-clipboard</code>. Optional: <code>tmux</code> <code>python3-pil</code> <code>python3-xlib</code> <code>gstreamer1.0-pipewire</code>, <code>pip install 'mcp&gt;=2'</code>. Rather use pip? <code>pipx install --system-site-packages .</code> keeps the system's D-Bus and GObject bindings in view.",
        "w2_t": "Install with pip",
        "w2_d": "Puts <code>computer-use-linux</code>, <code>computer-use-linux-mcp</code>, <code>computer-use-linux-http</code> and <code>computer-use-linux-agent</code> on your path. <code>comtypes</code>, for UI Automation, comes along.",
        "w3_t": "See what works",
        "w3_d": "No permission dialog. Windows running as administrator are reachable only if Computer Use Linux runs as administrator too.",
        "reqs_win": "Needs Python 3.9 or newer, started with the <code>py</code> launcher. <code>[all]</code> adds <code>pillow</code> for cropping and scaling screenshots and <code>mcp</code> for the MCP server. Tested under Wine 10, not yet on real Windows 10 or 11.",
        "m2_t": "Install with pip",
        "m2_d": "Puts the four commands on your path. <code>[all]</code> adds screenshot scaling and the MCP server.",
        "m3_t": "Grant access once",
        "m3_d": "Opens the Accessibility and Screen Recording prompts. Allow your terminal in System Settings → Privacy &amp; Security; it is not asked again.",
        "reqs_mac": "Needs Python 3.9 or newer. Optional: <code>tmux</code> for scrollback. Preview: tested against a fake Quartz, not yet on a real Mac.",

        "cta_h": "Give your agent the desktop.",
        "cta_p": "Unpack, install, approve once. For questions about the project, a partnership or an investment, write to us.",
        "talk": "Talk to us", "foot_former": "Tux by Larry Ewing, drawn with The GIMP.", "foot_contact": "Contact",
        "foot_security": "Security", "foot_contributing": "Contributing",

        "other_lang": "tr", "other_lang_label": "TR", "other_lang_name": "Türkçe", "other_lang_href": "/tr/",
        "home": "/", "path": "/", "media": "media/", "lang": "en", "og_locale": "en_US",
    },
    "tr": {
        "title": "Computer Use Linux — AI ajanın masaüstünü kullansın",
        "description": "Bir AI ajanının Linux, Windows ve macOS'ta masaüstünü görmesini ve kullanmasını sağlayan kabuk komutları: her pencere, gerçek fare ve klavye, adıyla kontroller ve ekranda açık terminaller.",
        "skip": "İçeriğe geç",
        "nav_label": "Bölümler", "nav_how": "Nasıl çalışır", "nav_replay": "Oturum",
        "nav_compare": "Karşılaştır", "nav_roadmap": "Yol haritası", "nav_install": "Kurulum",
        "nav_platforms": "Platformlar",
        "theme_label": "Açık / koyu tema",
        "eyebrow": "AI ajanları için masaüstü kontrolü · Linux · Windows · macOS",
        "h1a": "",
        "h1b": "Ajanına eller ver.",
        "lede": "Yapay zekâ ajanın her pencereyi görür, gerçek fare ve klavyeyi kullanır. Önce Linux, Windows ve macOS da.",
        "cta_download": "İndir", "cta_see": "Çalışırken gör",
        "copy": "Kopyala", "copied": "Kopyalandı",
        "hero_meta": "MIT · Linux · Windows · macOS (önizleme) · Python 3.9+",
        "mq_label": "Kurulumu belgelenmiş ortamlar",

        "prob_kicker": "Sorun",
        "prob_h": "Ajanlar terminalde yaşıyor. İşiniz ise ekranda.",
        "prob_p": "Kodlama ajanları dosya düzenler, build çalıştırır. İş bir ayarlar penceresine, çalışan bir uygulamaya ya da başka bir terminale dokunmayı gerektirdiği anda durur ve işi size geri verir. Bilinen çözümlerin her biri bir yerde tıkanır.",
        "breaks": "Tıkandığı yer:",
        "pa1_t": "Her adımda ekran görüntüsü",
        "pa1_d": "Model bütün ekrana bakar, koordinat tahmin eder, tıklar, sonra ne olduğunu görmek için bir ekran görüntüsü daha alır.",
        "pa1_b": "her adım bir görsel model çağrısıdır; yavaş ve pahalıdır, birkaç piksellik sapma yanlış tıklama demektir. Ekranda zaten yazılı olan metin bile görüntüden geri okunur.",
        "pa2_t": "Her uygulamaya ayrı entegrasyon",
        "pa2_d": "API'ler, SDK'lar ve tarayıcı sürücüleri kesindir; ama her biri tek bir programı kapsar ve ayrıca yazılıp bakımı yapılmalıdır.",
        "pa2_b": "API'si olmayan masaüstü uygulamaları ve ekranda zaten açık olan terminaller erişim dışında kalır.",
        "pa3_t": "X11 otomasyon betikleri",
        "pa3_d": "xdotool ve benzerleri, her istemcinin her pencereyi okuyup ona yazabildiği X11 için yapıldı.",
        "pa3_b": "Wayland bu kapıyı kapattı. Bilinen geçici çözüm ydotool ise <code>/dev/uinput</code>'a yazar; bu da root ya da bir udev kuralı ister.",
        "prob_close": "Computer Use Linux, masaüstünün zaten sunduğu en doğrudan kanalı kullanır; piksele ancak başka hiçbir şey kalmadığında başvurur.",

        "how_kicker": "Nasıl çalışır",
        "how_h": "Önce yapı. Piksel en son.",
        "how_p": "Computer Use Linux tek bir piksele bakmadan önce masaüstüne zaten ne bildiğini sorar. Bir alt basamağa ancak üstteki basamak verecek bir şey bulamadığında iner.",
        "lad1_t": "Pencere yöneticisine sor",
        "lad1_d": "Pencere yöneticisi her pencereyi başlığı, uygulaması, konumu ve odağıyla listeler: Linux'ta KWin, Sway, Hyprland ya da EWMH, Windows'ta Win32, macOS'ta CGWindowList. Ajan bir pencereyi öne getirebilir, küçültebilir ya da kapatabilir; başka hiçbir şey yayınlamayan uygulamalar dahil.",
        "lad2_t": "Erişilebilirlik ağacını oku, adıyla bas",
        "lad2_d": "Düğmeler, anahtarlar ve alanlar adları ve rolleriyle gelir; AT-SPI, UI Automation ya da macOS'un erişilebilirlik arayüzü üzerinden. Ajan “Koyu” anahtarına adıyla basar. Fare hiç oynamaz ve hiçbir şey kontrolün ekranda nerede çizildiğine bağlı değildir.",
        "lad3_t": "Terminal metnini doğrudan oku",
        "lad3_d": "Konsole sekmeleri ve tmux bölmeleri metinlerini, her birinde çalışan programla birlikte verir; Windows konsolları, Terminal.app ve iTerm2 de metnini verir. Ekran görüntüsü yok, OCR yok, odak değişmez.",
        "lad4_t": "Ancak o zaman: ekran görüntüsü ve piksel",
        "lad4_d": "Oyunlar, canvas uygulamaları ve <code>launch</code> ile başlatılmamış Chromium uygulamaları için. Görüntü tek pencereye kırpılır ve modele göre küçültülür; o görüntüdeki bir piksel ekrana geri çevrilir ve sistemin kendi girdi kanalıyla tıklanır: RemoteDesktop portalı, XTEST ya da Sway IPC, SendInput, CGEvent.",
        "via": "Kanal", "model_gets": "Modelin aldığı", "gets_text": "metin", "gets_image": "tek görüntü",
        "lp_structured": "yapısal", "lp_pixels": "piksel",
        "st_title_set": "Görünüm — Sistem Ayarları", "st_title_player": "Oynatıcı — Mozilla Firefox",
        "st_run": "Test paketi çalışıyor…", "st_failed": "2 hata · test_login, test_refresh", "st_ask": "Düzeltmemi ister misin? (e/h)",
        "st_appearance": "Görünüm", "st_colors": "Renkler", "st_fonts": "Yazı tipleri", "st_icons": "Simgeler", "st_dark": "Koyu", "st_accent": "Vurgu", "st_apply": "Uygula",
        "st_scale": "ölçek", "st_eq": "ekran = başlangıç + görüntü ÷ ölçek",
        "st_notree": "ağaç yayınlamıyor", "st_lift": "düz metin",
        "arch_h": "Her ajanla masaüstü arasında tek çekirdek",
        "arch_p": "Adaptörler yalnızca çekirdeği bilir; çekirdek yalnızca masaüstünün zaten sunduğu kanallarla konuşur. Bir backend eksikse geri kalanı çalışmaya devam eder ve <code>computer-use-linux caps</code> neyin kapalı olduğunu söyler.",
        "arch_alt": "Mimari: ajanın dört adaptörden biriyle (kabuk CLI, MCP, HTTP, metin döngüsü) Computer Use Linux çekirdeğine bağlanır; çekirdek masaüstüne her platformun zaten sunduğu kanallardan ulaşır: pencereler için KWin, Win32 ya da CGWindowList; kontroller için AT-SPI, UI Automation ya da AX; girdi için RemoteDesktop portalı, SendInput ya da CGEvent; açık terminaller için Konsole, Windows konsolları ya da Terminal.app; kendi kabuğu için tmux, PTY ya da cmd.exe; ekran görüntüsü için grim, GDI ya da screencapture.",
        "arch_agent": "Ajanın", "arch_agent_s": "her harness, her model",
        "arch_text": "Metin döngüsü", "arch_core": "Çekirdek", "arch_desk": "Masaüstün",
        "a_win": "Pencereler", "a_ctl": "Adıyla kontroller", "a_in": "Fare + klavye",
        "a_term": "Açık terminaller", "a_sh": "Kendi kabuğu", "a_shot": "Ekran görüntüleri",

        "replay_kicker": "Oturum",
        "replay_h": "Bir oturumun tekrarı",
        "replay_note": "Komutlar ve çıktılar, CLI'ın yazdığı biçimin birebir aynısı. Masaüstü çizimdir; her komutun nereye dokunduğunu görebilesin diye.",
        "replay_chapters": "Tekrar bölümleri",
        "ch0": "Bak", "ch1": "Terminali oku", "ch2": "Cevap ver", "ch3": "Adıyla bas", "ch4": "Gördüğüne tıkla",
        "play": "Oynat", "pause": "Durdur", "again": "Tekrar oynat",

        "reach_kicker": "Erişim",
        "reach_h": "Neye uzanır",
        "reach_note": "Linux'ta, Windows'ta ve macOS'ta aynı komutlar. Her yüzey, sistemin sunduğu en doğrudan kanalı kullanır (aşağıdaki platform tablosu hangisi olduğunu gösterir); biri eksikse <code>computer-use-linux caps</code> bunu söyler.",
        "th_cmd": "Komutlar",
        "r_win": "Pencereler", "r_win_n": "Ekrandaki her pencere; erişilebilirlik ağacı yayınlamayan uygulamalar dahil.",
        "r_mouse": "Fare", "r_mouse_n": "Her tıktan hemen sonra imleciniz eski yerine konur.",
        "r_keys": "Klavye",
        "r_keys_n": "Her dil. Metin Unicode olarak gider; kanalın taşıyamadığı karakter yapıştırılır, panonuz geri yüklenir.",
        "r_names": "Adıyla kontroller", "r_names_n": "Düğmelere ve anahtarlara, fareyi hiç oynatmadan basar.",
        "r_launch": "Adıyla Electron", "r_launch_n": "Discord'u, VS Code'u ya da Slack'i ağaçları açık başlatır; onların düğmelerinin de adı olur.",
        "r_terms": "Açık terminaller", "r_terms_n": "Her birinde ne çalıştığını gösterir: claude, ssh, vim, bir build.",
        "r_shell": "Kendi kabuğu", "r_shell_n": "Oturumlar çağrılar arasında yaşar; bir şeyi başlatıp sonra dönüp bakabilir.",
        "r_cursor": "Ajan imleci", "r_cursor_n": "Ajanın çalıştığı yere ikinci, görünür bir ok gider: kısa ve neredeyse düz; fark edersiniz ama gözünüzü yormaz. Fareniz sizde kalır: tıklamalar içinden geçer, odak kaymaz.",
        "r_shot": "Ekran", "r_shot_n": "Kırpma ve ölçek hatırlanır; <code>click X Y --from-shot</code> doğru piksele düşer. Wayland'de kare, giriş servisinin zaten açık tuttuğu ekran yayınından kopyalanır, her monitörün yayını ayrıdır, yaklaşık 0,1 sn sürer. Varsayılan olarak etkin pencerenin monitörü gelir; <code>--region</code> yakınlaştırır.",
        "r_par": "Aynı anda birden çok ajan", "r_par_n": "Her ajana <code>--agent</code> ile ad verin: kendi arka plan servisi, kendi Material Bibata renginde imleci ve kendi son ekran görüntüsü olur. Okuma paralel yürür; tık ve tuşlar sırayla gider, <code>type --window</code> öne alma ile yazmayı tek adımda yapar, başka ajan araya girip odağı çalamaz.",
        "r_caps": "Bir şey eksik mi?", "r_caps_n": "Tek komut, bu makinede hangi kanalların çalıştığını ve geri kalanı için hangi paketlerin gerektiğini söyler.",
        "plat_kicker": "Platformlar",
        "plat_h": "Üç masaüstü, tek komut seti.",
        "plat_p": "Ref'ler, çıktı ve bayraklar her yerde aynı. Altta her platform kendi kanalını kullanır; tablo hangisi olduğunu gösterir. Her birinin ne kadar test edildiği ortam ortam yazılı, yuvarlanmadan.",
        "preview": "Önizleme",
        "os_tested": "Test durumu",
        "os_linux_s": "KDE Plasma 6, GNOME, X11, Sway, Hyprland",
        "os_win_s": "Windows 10 ve 11 için yazıldı",
        "os_mac_s": "Quartz olayları ve erişilebilirlik arayüzü",
        "tb_real": "Gerçek masaüstü",
        "tb_xvfb": "Xvfb sandbox",
        "tb_fake": "Sahte IPC",
        "tb_none": "Test edilmedi",
        "tb_wine": "{{wine_result}} geçti",
        "tb_mock": "Sahte Quartz",
        "env_mac_n": "Birim testleri",
        "env_kde": "Gerçek masaüstünde çalıştırıldı. Girdi testleri kendi D-Bus'ı, sanal KWin'i, portalı ve PipeWire'ı olan bir sandbox'ta koşar.",
        "env_x11": "Ekransız bir X sunucusunda uçtan uca test: XTEST girdisi, EWMH pencereleri, ekran görüntüsü, CLI.",
        "env_wl": "hyprctl yerine sahtesi konur; henüz gerçek bir compositor'da çalıştırılmadı.",
        "env_sway": "Ekransız çalışan gerçek bir Sway 1.10: pencereler, Sway IPC ile tıklama ve kaydırma, wtype ile yazma, grim ile ekran görüntüsü.",
        "tb_sway": "Ekransız Sway",
        "env_gnome": "Gerçek bir ekransız GNOME Shell 48 (Mutter) üzerinde doğrulandı: AT-SPI ile pencere listesi ve isimle bul/tıkla, fare ve klavye girişi, kaydırma, ekran görüntüsü. Giriş RemoteDesktop portalı ile (bir kez onay ister); ekransız kurulumlar doğrudan Mutter girişini seçebilir. Çok monitör ve etkileşimli portal diyaloğu henüz test edilmedi.",
        "tb_gnome": "Ekransız GNOME",
        "env_win": "Wine içinde gerçek Windows Python'u; gerçek bir Notepad penceresi ve cmd.exe konsoluyla. Henüz gerçek Windows 10 ya da 11 donanımında çalıştırılmadı.",
        "env_win2": "İsimle tıklama sınanamadı: Wine'ın UI Automation'ı gezilecek bir denetim ağacı vermiyor.",
        "env_mac": "Mantık, sahte bir Quartz kütüphanesiyle birim testinden geçti. Henüz gerçek bir Mac'te çalıştırılmadı.",
        "env_mac2": "Erişilebilirlik ve Ekran Kaydı izni Sistem Ayarları'ndan bir kez verilir.",
        "tb_legend": "Dolu: gerçek masaüstü. Çerçeve: ekransız ya da Wine altında çalışan gerçek bir görüntü sunucusu. Amber: mantık sahtelerle sınandı. Kesikli: test edilmedi.",
        "pm_caption": "Her yeteneğin Linux, Windows ve macOS'ta kullandığı kanal",
        "pm_cap": "Yetenek",
        "pm_rows": "Ekrandaki her pencere|Gerçek fare|Gerçek klavye|Butona adıyla basma|Ağacı açık Electron ve Chromium|Açık terminaller|Kendi terminali|Görünür ajan imleci|Ekran görüntüsü|Paralel ajanlar",
        "pm_note_gnome": "GNOME'da yalnızca AT-SPI",
        "pm_note_wine": "Wine'da sınanamadı",
        "pm_dim": "{{surfaces}} yüzey × {{platforms}} platform",
        "pm_src": "Kanallar, sayfa her üretildiğinde proje README'sinden okunur.",

        "watch_kicker": "Terminaller",
        "watch_h": "Sekiz ajan açık mı? Biri diğerlerini yönetebilir.",
        "watch_p1": "Her Konsole sekmesi ve tmux bölmesi ön plandaki programıyla listelenir; Windows konsolları, Terminal.app ve iTerm2 pencereleri de listededir. Bir ajan başka bir ajanın ekranını okuyabilir, sorusuna cevap verebilir ya da <code>--key C-c</code> ile durdurabilir.",
        "watch_p2": "Bunların hiçbiri pencere odağı ya da klavyeniz gerektirmez. O çalışırken siz de çalışmaya devam edersiniz.",
        "watch_cap": "Çıktı CLI'ın birebir biçiminde; terminal adları örnektir. Son iki komut test sandbox'ında çalıştı.",

        "pixels_kicker": "Son çare",
        "pixels_h": "Okunacak bir şey yoksa bakar.",
        "pixels_p": "Oyunlar, canvas uygulamaları ve <code>computer-use-linux launch</code> olmadan başlatılan Chromium uygulamaları kontrollerini yayınlamaz. Tek pencereye kırpılmış ve modele göre küçültülmüş bir ekran görüntüsü alın; model o görüntüdeki piksele tıklar, Computer Use Linux onu ekrana geri çevirir.",
        "diag_title": "Üç monitörlü masaüstündeki bir pencere kırpılır, 800'e 900 boyutuna küçültülür ve görüntüdeki bir nokta ekran koordinatına geri çevrilir.",
        "diag_cap": "Üç monitörlü bir düzen, ölçekli. Tek nokta, iki koordinat sistemi.",

        "cmp_kicker": "Karşılaştırma",
        "cmp_h": "Nerede duruyor",
        "cmp_p": "Ürünlerle değil, bugün kullanılan araç türleriyle karşılaştırma. Her yaklaşımın bir yeri var; tablo, Computer Use Linux'un yapmak için tasarlandığı işte nerede durduklarını gösteriyor.",
        "c_shot": "Yalnızca ekran görüntüsüyle çalışan bilgisayar kullanım ajanları",
        "c_rpa": "Klasik RPA ve xdotool betikleri",
        "c_api": "Uygulamaya özel API ve SDK'lar",
        "yes": "Evet", "no": "Hayır", "partly": "Kısmen",
        "cr1": "Kontrollere koordinatla değil, adıyla basar",
        "c1u": "AT-SPI · UI Automation · AX",
        "c1s": "koordinatı görüntüden tahmin eder",
        "c1r": "bazı RPA araçları seçici kullanır; xdotool koordinata tıklar",
        "c_inapp": "yalnızca o uygulamada",
        "cr2": "Ekrandaki metni görsel model olmadan okur",
        "c2u": "erişilebilirlik ağacı ve terminal metni",
        "c2s": "her okuma bir görüntüdür",
        "c2r": "araca bağlı",
        "cr3": "Okunacak hiçbir şey yayınlamayan uygulamalarda çalışır",
        "c3u": "ekran görüntüsüne düşer",
        "c3s": "asıl çalışma biçimi",
        "c3r": "kör koordinatlar",
        "c3a": "API gerekir",
        "cr4": "Zaten açık terminalleri okur ve onlara cevap verir",
        "c4u": "Konsole · tmux · Windows konsolları · Terminal.app",
        "c4s": "pencere görünürse, pikselden",
        "c4r": "yazabilir, okuyamaz",
        "c4a": "kapsam dışı",
        "cr5": "Root ya da yönetici yetkisi olmadan çalışır, Wayland dahil",
        "c5u": "Wayland'de portal; Windows ve macOS'ta kullanıcı yetkisi",
        "c5s": "kuruluma bağlı; çoğu zaman sanal makine",
        "c5r": "yalnızca X11 ya da /dev/uinput için root",
        "c5a": "girdiye dokunmaz",
        "cr6": "Her ajana tek bir kabuk komutuyla takılır",
        "c6u": "ayrıca MCP, HTTP ve metin döngüsü",
        "c6s": "çoğunlukla tek bir modelin araç biçimine bağlı",
        "c6r": "o da bir komut",
        "c6a": "her uygulamaya ayrı entegrasyon",
        "cmp_note": "Ürünler değil, kategoriler. “Evet”, yaklaşımın bunu kutudan çıktığı gibi yaptığı anlamına gelir; “Kısmen”, araca ya da kuruluma bağlı demektir.",

        "num_kicker": "Rakamlar",
        "num_h": "Rakamlarla",
        "num_note": "Bu sayfa her üretildiğinde v{{version}} kaynak kodundan sayılır. Tahmin yok, öngörü yok.",
        "n_mcp": "MCP aracı", "n_cli": "CLI komutu",
        "n_ways": "bağlanma yolu: kabuk, MCP, HTTP, metin döngüsü",
        "n_surf": "ulaştığı masaüstü yüzeyi",
        "n_harn": "kurulumu belgelenmiş harness",
        "n_tests": "test paketi; {{sandbox_suites}} tanesi atılabilir bir masaüstünde",
        "n_loc": "satır Python, çekirdek ve adaptörler",
        "n_root": "gereken root ya da yönetici yetkisi",

        "why_kicker": "Neden şimdi",
        "why_h": "Parçalar yerine oturdu.",
        "why_p": "Öngörüye gerek yok. Araçlar zaten bu noktada.",
        "why1_t": "Ajanlar zaten terminalde çalışıyor",
        "why1_d": "Claude Code, Codex, Aider ve Gemini CLI gibi kodlama ajanları bir kabukta çalışır. Hepsinin ortak tek arayüzü kabuk komutudur; Computer Use Linux da bu arayüzü konuşur.",
        "why2_t": "MCP ortak bir araç protokolü oldu",
        "why2_d": "Editörler ve ajan istemcileri araçlarını MCP üzerinden yükler. Tek bir Computer Use Linux sunucusu hepsine aynı masaüstü araçlarını verir; ekran görüntüleri görsel olarak döner.",
        "why3_t": "Linux masaüstleri Wayland'e geçti",
        "why3_d": "Wayland, eski otomasyonun dayandığı X11 kestirmelerini kaldırdı. Resmî giriş yolu, kullanıcıya bir kez soran xdg-desktop-portal RemoteDesktop arayüzüdür. Linux'ta Computer Use Linux bunun üzerine kurulu.",

        "rm_kicker": "Yol haritası",
        "rm_h": "Bugün olan, sırada olan",
        "rm_p": "Sol sütun bugün indirdiğiniz pakette var. Sağ sütun planlandı, henüz yapılmadı.",
        "rm_now": "Bugün v{{version}} içinde", "rm_next": "Planlanan",
        "sh1": "KDE Plasma: KWin betikleriyle her pencere, bir kez onaylanan RemoteDesktop portalı üzerinden fare ve klavye",
        "sh2": "Aynı komutların arkasında X11 (XTEST, EWMH), Sway ve Hyprland (kendi IPC'leri); Sway'de fare için ek paket gerekmez",
        "sh3": "Açık Konsole sekmelerini ve tmux bölmelerini okuma ve onlara yazma",
        "sh4": "{{mcp_tools}} MCP aracı, {{cli_cmds}} CLI komutu, bir HTTP API ve tool calling'i olmayan modeller için metin döngüsü",
        "sh5": "Toplam {{suites}} test paketi: CI'da Python 3.11–3.13 üzerinde 36 çevrimdışı başsız paket artı yalıtılmış Wayland/KWin, Xvfb, başsız Sway, başsız GNOME ve Wine sandbox'ları",
        "sh6": "Windows: Win32 pencereleri, SendInput ile Unicode girdi, GDI ekran görüntüsü, UI Automation, açık konsolları okuma ve onlara yazma",
        "sh7": "macOS önizlemesi: Quartz girdisi, CGWindowList pencereleri, erişilebilirlik ağacı, Terminal.app, iTerm2 ve tmux",
        "sh8": "Bir pip paketi: Linux'ta, Windows'ta ve macOS'ta <code>pip install .[all]</code>",
        "sh9": "Electron ve Chromium uygulamaları adıyla: <code>computer-use-linux launch vesktop</code> onları ağaçları açık başlatır",
        "sh10": "Sade ağaç: gizli öğeler ve boş sarmalayıcılar çıkarılır, her kontrol tıklamak için gereken ref'i taşır",
        "sh11": "Pencereler, terminaller ve erişilebilirlik ağacı canlı MCP kaynakları olarak",
        "sh12": "Başka bir makineyi yönetmek için HTTP adaptörüne token dosyalı ve TLS'li kullanıcı servisi",
        "rm2_t": "Gerçek Hyprland ve ekransızın ötesinde GNOME.",
        "rm2_d": "Hyprland'i sahte IPC yerine gerçek bir compositor'da çalıştırmak (KMS aygıtı gerekiyor); GNOME'u birden çok monitör ve etkileşimli portal diyaloğuyla test etmek.",
        "rm5_t": "Gerçek Windows ve Mac donanımı.",
        "rm5_d": "Testleri Windows 10 ve 11'de ve bir Mac'te koşmak, sonra önizleme etiketini kaldırmak.",
        "sh13": "Linux, Windows ve macOS'ta farenize dokunmayan görünür ajan imleci; her adaptörden: MCP, HTTP, CLI",
        "sh14": "Linux'ta daha hızlı: ekran görüntüsü canlı PipeWire yayınından, her monitöre ayrı yayın (1,6 sn yerine 0,1 sn), imleç animasyonunu hiç beklemeyen tıklamalar",
        "spd_kicker": "Hız",
        "spd_h": "Bir tık bir model turu değil, milisaniye.",
        "spd_p": "v0.7'den beri ajan tıklar arasında saniyelerce beklemiyor. Yavaşlık dört yerdeydi: her komut için yeni süreç, her tıktan önce pencerenin baştan okunması, tıkı bekleten imleç animasyonu ve her adımı doğrulamak için ayrı bir model turu.",
        "spd1_t": "Sıcak servis",
        "spd1_d": "İlk <code>computer-use-linux</code> çağrısı arka planda bir servis başlatır; sonraki çağrılar bağlantıları yeniden kurmak yerine onunkileri kullanır. Kod değişince kendini yeniler, boşta kalınca kapanır.",
        "spd1_m": "CLI çağrısı 120 → 55–70 ms",
        "spd2_t": "Pencere baştan okunmaz",
        "spd2_d": "Tıktan önce yalnızca öğeye giden yol okunur. Kimliği hâlâ tutuyorsa ağacın geri kalanı atlanır; bir şey kaydıysa tam okuma öğeyi konumla değil kimlikle bulur.",
        "spd2_m": "ref çözümleme 18 → 3 ms",
        "spd3_t": "Daha az model turu",
        "spd3_d": "<code>do</code> birden çok adımı tek çağrıda çalıştırır, ilk hatada durur. <code>--after</code> neyin değiştiğini yeni ref'lerle yazar; doğrulama ayrı tur olmaz. <code>wait</code> içeride yoklar.",
        "spd3_m": "N eylem + doğrulama = 1 çağrı",
        "spd4_t": "0,1 saniyede ekran görüntüsü",
        "spd4_d": "Kare zaten açık olan ekran yayınından kopyalanır, her monitörün yayını ayrıdır; ekran görüntüsü artık yavaş portal yolundan geçmez.",
        "spd4_m": "1,6 sn → 0,1 sn, üç monitör",
        "spd5_t": "Çok monitörde okunur",
        "spd5_d": "Varsayılan olarak yalnız etkin pencerenin monitörü çekilir; üç ekran tek resme küçülmez, yazı net kalır. <code>--region</code> yakınlaştırır, <code>--screen</code> başka monitörü seçer.",
        "spd5_m": "görüntü ölçeği 0,32 → 0,82",
        "spd6_t": "Paralel ajanlar",
        "spd6_d": "Her ajana <code>--agent</code> ile ad ver. Her birinin kendi servisi, kendi renginde imleci ve kendi son ekran görüntüsü olur; bir ajanın beklemesi ötekini durdurmaz.",
        "spd6_m": "öteki ajan: 4,75 sn → 0,2 sn",
        "spd_measured": "Ölçülen",
        "spd_cap": "Xvfb'de bir GTK test uygulamasının gerçek çıktısı; ilk üç değer orada <code>computer-use-linux bench</code> ve <code>CUL_TRACE=1</code> ile ölçüldü. Son üçü üç monitörlü gerçek bir KDE Plasma masaüstünde ölçüldü.",
        "sh15": "v0.7 hız: CLI için arka plan servisi, ref hızlı yolu, <code>do</code> ve <code>cul_batch</code> ile toplu adımlar, <code>--after</code> değişiklik raporu, <code>wait</code>, <code>click-text</code>, <code>fill</code>, <code>bench</code> ve adım adım süre",
        "sh16": "v0.8 genişlemesi: arka plan girdisi (KDE/GNOME sanal kalem, CDP DevTools, Hyprland tuş durumu), paket içi GNOME Shell eklentisi, <code>niri</code>/<code>labwc</code>/<code>i3</code>, <code>kitty</code>/<code>wezterm</code>/<code>screen</code>, MCP <code>ToolAnnotations</code>, <code>.claude-plugin</code> eklenti manifesti, AT-SPI sertleştirme ve 36 çevrimdışı CI paketi",
        "rm6_t": "Olay güdümlü yenileme.",
        "rm6_d": "Erişilebilirlik değişiklik olaylarını dinleyip değişmemiş pencereyi hiç okumamak; v0.7'yi gerçek KDE masaüstünde ölçmek.",

        "connect_kicker": "Bağlantı",
        "connect_h": "Ajanına bağla",
        "connect_note": "Aynı çekirdek, dört giriş. Harness'ın hangisini konuşuyorsa onu seç.",
        "t_shell": "Kabuk", "t_text": "Yalnız metin modeli",
        "p_shell": "Komut çalıştırabilen her harness: Claude Code, Codex, Aider, opencode, bir cron işi. Ajana skill metnini ver, gerisini bilir.",
        "p_shell_c": "# ajanının talimatlarına yapıştır",
        "p_mcp": "Claude Code, Claude Desktop, Cursor ve diğer MCP istemcileri için stdio üzerinden {{mcp_tools}} araç (<code>mcp&gt;=2</code>). Minimal ortamlı istemcilerde masaüstü ortam değişkenlerini (<code>DISPLAY</code>, <code>WAYLAND_DISPLAY</code>, <code>DBUS_SESSION_BUS_ADDRESS</code>) otomatik kurtarır ve AT-SPI yoksa güvenli biçimde düşer; ekran görüntüleri görsel olarak döner, <code>cul_batch</code> birden çok adımı tek çağrıda yapar.",
        "p_http": "Başka makinedeki ajanlar için. Varsayılan olarak yalnızca localhost'u dinler; başka bir adrese token olmadan açılmayı reddeder.",
        "p_text": "Tool calling'i olmayan yerel modeller için. Model <code>computer-use-linux</code> satırları yazar; döngü onları çalıştırır ve çıktıyı geri besler, ta ki model <code>DONE</code> yazana dek.",
        "p_text_goal": "Hesap makinesini aç, 7×8 hesapla, sonucu oku",

        "trust_kicker": "Güvenlik",
        "trust_h": "Makinene ne yapar",
        "f1_t": "Bir kez sorar", "f1_d": "Wayland'de masaüstü ilk seferde bir uzaktan kontrol penceresi açar; <em>Allow restoring</em> kutusunu işaretleyin, bir daha sormaz (geri almak için <code>~/.config/computer-use-linux/portal.json</code> dosyasını silin). macOS'ta Erişilebilirlik ve Ekran Kaydı izni bir kez verilir. Windows ve X11 sormaz.",
        "f2_t": "İmlecini geri verir", "f2_d": "Ekranda tek imleç vardır. Tık onu ödünç alır ve eski yerine geri koyar.",
        "f3_t": "Root yok, yönetici yok", "f3_d": "<code>/dev/uinput</code> yok, sürücü yok, başka kullanıcı olarak çalışan servis yok. Windows'ta sizin hesabınızla çalışır; yönetici olarak çalışan pencerelere ancak Computer Use Linux da yönetici olarak çalışırsa ulaşır.",
        "f4_t": "Ağa kapalı", "f4_d": "HTTP adaptörü en az 24 karakterlik bir token olmadan localhost dışını dinlemez. Token komut satırı yerine bir dosyada durabilir, trafik TLS üzerinden akabilir. Tarayıcıdan gelen istekler reddedilir; bir web sayfası localhost üzerinden masaüstünüzü süremez.",
        "f5_t": "Zarar veremeyeceği yerde test edilir", "f5_d": "Girdi testleri, kendi D-Bus'ı, sanal KWin'i, kendi portalı ve PipeWire'ı olan atılabilir bir masaüstünde koşar. X11 Xvfb'de, Windows ekransız bir görüntüde ayrı bir Wine prefix'inde çalışır; ayrıca 36 çevrimdışı birim/mantık paketi Python 3.11–3.13 üzerinde başsız CI'da koşar. Yetki sınırları <code>SECURITY.md</code> içinde belgelenmiştir.",
        "limits_h": "Sınırlar",
        "l1": "Linux: KDE Plasma 6 Wayland gerçek masaüstünde, X11 gerçek bir X sunucusunda (Xvfb), Sway gerçek bir ekransız compositor'da, GNOME Shell 48 gerçek bir ekransız compositor'da, Hyprland/i3/niri/labwc sahte IPC ile test edildi. Paket içi GNOME Shell eklentisi (<code>setup-gnome</code>) yerel pencere yönetimi ve sanal kalem ile arka plan girdisi açar.",
        "l2": "Windows: Wine 10 üzerinde test edildi; gerçek Windows 10/11'de doğrulanmadı. Wine'ın UI Automation'ı denetim ağacını gezemediği için isimle tıklama Wine'da sınanamadı. Yönetici olarak çalışan pencerelere yalnızca yönetici olarak çalışan Computer Use Linux ulaşır (UIPI).",
        "l3": "macOS: kod yazıldı ve mantığı sahte Quartz ile test edildi, ama gerçek bir Mac'te henüz doğrulanmadı; önizleme sürümü.",
        "l4": "Konsole yalnızca görünen ekranı verir. Geçmiş satırlar için ajanı tmux içinde çalıştırın.",
        "l5": "Electron ve Chromium uygulamaları ağaçlarını yalnızca <code>--force-renderer-accessibility</code> ile başlatılınca yayınlar. <code>computer-use-linux launch</code> bu bayrağı ekler, ama zaten çalışan bir uygulamanın yeniden başlatılması gerekir. Oyunlar ve canvas uygulamaları ekran görüntüsü ve koordinatla kullanılır.",
        "l6": "Linux'ta görünür ajan imleci X11 ya da XWayland ister; XWayland'siz Sway'de görünmez. Windows imleci Wine'da sınandı; macOS imleci henüz gerçek bir Mac'te çalıştırılmadı.",

        "install_kicker": "Kurulum",
        "install_h": "Üç adımda kurulum",
        "install_os_label": "İşletim sistemi",
        "s1_t": "İndir ve aç",
        "s2_t": "Komutları kur",
        "s2_d": "<code>computer-use-linux</code>, <code>computer-use-linux-mcp</code>, <code>computer-use-linux-http</code> ve <code>computer-use-linux-agent</code> komutlarını <code>~/bin</code> altına koyar, eksik paketleri listeler.",
        "s3_t": "Erişimi bir kez ver",
        "s3_d": "Erişilebilirlik ağacını açar; Wayland'de masaüstünün uzaktan kontrol penceresini getirir: <em>Allow restoring</em> işaretle, <em>Share</em>'e bas. X11 bir şey sormaz.",
        "reqs": "Gerekli: <code>python3-dbus</code> <code>python3-gi</code> <code>xdg-desktop-portal-kde</code> <code>pipewire</code> <code>wl-clipboard</code>. İsteğe bağlı: <code>tmux</code> <code>python3-pil</code> <code>python3-xlib</code> <code>gstreamer1.0-pipewire</code>, <code>pip install 'mcp&gt;=2'</code>. pip ile kurmak isterseniz: <code>pipx install --system-site-packages .</code> sistemdeki D-Bus ve GObject paketlerini görünür tutar.",
        "w2_t": "pip ile kur",
        "w2_d": "<code>computer-use-linux</code>, <code>computer-use-linux-mcp</code>, <code>computer-use-linux-http</code> ve <code>computer-use-linux-agent</code> komutlarını kurar. UI Automation için <code>comtypes</code> da birlikte gelir.",
        "w3_t": "Neyin çalıştığına bak",
        "w3_d": "İzin penceresi yok. Yönetici olarak çalışan pencerelere yalnızca Computer Use Linux da yönetici olarak çalışırsa ulaşılır.",
        "reqs_win": "Gerekli: Python 3.9 ya da daha yenisi, <code>py</code> başlatıcısıyla. <code>[all]</code>, ekran görüntüsünü kırpıp küçültmek için <code>pillow</code> ve MCP sunucusu için <code>mcp</code> ekler. Wine 10 altında test edildi; gerçek Windows 10/11'de henüz değil.",
        "m2_t": "pip ile kur",
        "m2_d": "Dört komutu kurar. <code>[all]</code> ekran görüntüsü küçültmeyi ve MCP sunucusunu ekler.",
        "m3_t": "Erişimi bir kez ver",
        "m3_d": "Erişilebilirlik ve Ekran Kaydı izin istemlerini açar. Sistem Ayarları → Gizlilik ve Güvenlik'te terminalinize izin verin; bir daha sorulmaz.",
        "reqs_mac": "Gerekli: Python 3.9 ya da daha yenisi. İsteğe bağlı: geçmiş satırlar için <code>tmux</code>. Önizleme: sahte Quartz ile test edildi, gerçek bir Mac'te henüz değil.",

        "cta_h": "Ajanına masaüstünü ver.",
        "cta_p": "Aç, kur, bir kez onayla. Proje, iş birliği ya da yatırım hakkında sorularınız için bize yazın.",
        "talk": "Bizimle konuşun", "foot_former": "Tux: Larry Ewing, The GIMP ile çizildi.", "foot_contact": "İletişim",
        "foot_security": "Güvenlik", "foot_contributing": "Katkı",

        "other_lang": "en", "other_lang_label": "EN", "other_lang_name": "English", "other_lang_href": "/",
        "home": "/tr/", "path": "/tr/", "media": "../media/", "lang": "tr", "og_locale": "tr_TR",
    },
}

# Değeri HTML içeren anahtarlar (geri kalanı kaçışlanır)
RAW = {"reach_note", "r_shot_n", "watch_p1", "p_text", "f1_d", "f3_d", "s2_d", "s3_d", "reqs",
       "pa3_b", "arch_p", "sh8", "sh9", "lad4_d", "pixels_p", "l5", "w2_d", "reqs_win", "m2_d", "m3_d", "reqs_mac",
       "spd1_d", "spd3_d", "spd_cap", "sh15", "sh16", "f5_d", "p_mcp", "spd5_d", "spd6_d", "r_par_n"}
# Derlemede üretilen, HTML içeren değerler
GENERATED_RAW = {"replay_json", "h1_html", "marquee_html", "arch_svg_h", "arch_svg_v", "plat_matrix", "jsonld"}

esc = html.escape


# ---------------------------------------------------------------- üreticiler
def h1_html(t: dict) -> str:
    """Başlık kelimeleri maskeli satırlara bölünür; JS yoksa düz metin gibi görünür."""
    out, i = [], 0
    for cls, line in (("l1", t["h1a"]), ("l2", t["h1b"])):
        if not line.strip():
            continue
        words = []
        for w in line.split():
            words.append(f'<span class="w"><span style="--wi:{i}">{esc(w)}</span></span>')
            i += 1
        out.append(f'<span class="l {cls}">{" ".join(words)}</span>')
    return " ".join(out)


def marquee_html(lang: str) -> str:
    items = []
    for name in harness_names():
        if name in HARNESS_GENERIC:
            items.append((HARNESS_GENERIC[name][lang], True))
        else:
            items.extend((p.strip(), False) for p in name.split(" / "))
    lis = "".join(f'<li class="{"gen" if g else ""}">{esc(n)}</li>' for n, g in items)
    return lis


def plat_matrix(lang: str, t: dict) -> str:
    """Platform x yetenek tablosu. Kanallar README tablosundan okunur; masaüstünde
    tablo, dar ekranda her satır bir kart olur (CSS, data-os etiketleriyle)."""
    head, rows = readme_matrix()
    labels = t["pm_rows"].split("|")
    if len(labels) != len(rows):
        raise SystemExit(f"[{lang}] pm_rows {len(labels)} satır, README {len(rows)}")
    # (satır, platform) -> hücre altı not; README "Sınırlar" ile aynı uyarılar
    notes = {(0, "Linux"): t["pm_note_gnome"], (3, "Windows"): t["pm_note_wine"]}

    def th_os(name: str) -> str:
        tag = f' <span class="pv">{esc(t["preview"])}</span>' if name == "macOS" else ""
        return f'<th scope="col">{esc(name)}{tag}</th>'

    def td(os_name: str, body: str, note: str = "") -> str:
        small = f"<small>{esc(note)}</small>" if note else ""
        return f'<td data-os="{esc(os_name)}">{body}{small}</td>'

    out = [f'<table class="pm"><caption class="sr">{esc(t["pm_caption"])}</caption>',
           f'<thead><tr><td><span class="pm-cap">{esc(t["pm_cap"])}</span></td>{"".join(th_os(h) for h in head)}</tr></thead><tbody>']
    for i, (label, (_, cells)) in enumerate(zip(labels, rows)):
        tds = "".join(td(h, f'<span class="pm-ch">{esc(cell_text(c, lang))}</span>', notes.get((i, h), ""))
                      for h, c in zip(head, cells))
        out.append(f'<tr><th scope="row">{esc(label)}</th>{tds}</tr>')
    out.append("</tbody></table>")
    return "".join(out)


def arch_svgs(t: dict) -> tuple[str, str]:
    """Mimari diyagramı iki yönde (yatay masaüstü, dikey mobil) üretir."""
    agent = (t["arch_agent"], t["arch_agent_s"])
    adapters = [("Shell CLI", "computer-use-linux"), ("MCP", "computer-use-linux-mcp"),
                ("HTTP", "computer-use-linux-http"), (t["arch_text"], "computer-use-linux-agent")]
    core = (t["arch_core"], "computer_use_linux.py")
    # başlık: yetenek; alt satır: Linux · Windows · macOS'taki kanal
    channels = [(t["a_win"], "KWin · Win32 · CGWindowList"), (t["a_ctl"], "AT-SPI · UIA · AX"),
                (t["a_in"], "portal · SendInput · CGEvent"), (t["a_term"], "Konsole · wincon · Terminal"),
                (t["a_sh"], "tmux · PTY · cmd.exe"), (t["a_shot"], "grim · GDI · screencapture")]
    desk = (t["arch_desk"], "Linux · Windows · macOS")

    def node(nid, x, y, w, h, title, sub, cls=""):
        cx = x + w / 2
        return (f'<g class="an {cls}" data-an="{nid}">'
                f'<rect class="an-box" x="{x}" y="{y}" width="{w}" height="{h}" rx="10"/>'
                f'<rect class="an-hit" x="{x}" y="{y}" width="{w}" height="{h}" rx="10"/>'
                f'<text class="an-t" x="{cx}" y="{y + h / 2 - 3}" text-anchor="middle">{esc(title)}</text>'
                f'<text class="an-s" x="{cx}" y="{y + h / 2 + 14}" text-anchor="middle">{esc(sub)}</text></g>')

    def path(pid, d, stage):
        return f'<path class="ap" data-ap="{pid}" data-stage="{stage}" d="{d}" pathLength="1"/>'

    def svg(vb, paths, nodes, cls):
        return (f'<svg class="arch-svg {cls}" viewBox="{vb}" role="img" aria-label="{esc(t["arch_alt"], quote=True)}">'
                f'<g class="ap-g">{"".join(paths)}</g><g class="pk-g"></g>{"".join(nodes)}</svg>')

    # ----- yatay: 1160 x 470
    H, cy = 470, 235
    A = (0, cy - 60, 180, 120)
    ad = [(270, cy + (k - 1.5) * 72 - 23, 170, 46) for k in range(4)]
    C = (530, cy - 60, 150, 120)
    ch = [(738, cy + (j - 2.5) * 66 - 24, 225, 48) for j in range(6)]
    D = (982, cy - 70, 178, 140)

    def hcurve(x1, y1, x2, y2):
        m = (x1 + x2) / 2
        return f"M{x1} {y1} C{m} {y1} {m} {y2} {x2} {y2}"

    hp, hn = [], []
    for k, b in enumerate(ad):
        hp.append(path(f"a{k}", hcurve(A[0] + A[2], cy, b[0], b[1] + b[3] / 2), 0))
        hp.append(path(f"b{k}", hcurve(b[0] + b[2], b[1] + b[3] / 2, C[0], cy), 1))
    for j, b in enumerate(ch):
        hp.append(path(f"c{j}", hcurve(C[0] + C[2], cy, b[0], b[1] + b[3] / 2), 2))
        hp.append(path(f"d{j}", hcurve(b[0] + b[2], b[1] + b[3] / 2, D[0], cy), 3))
    hn.append(node("A", *A, *agent, "an-agent"))
    hn += [node(f"ad{k}", *b, *adapters[k]) for k, b in enumerate(ad)]
    hn.append(node("C", *C, *core, "an-core"))
    hn += [node(f"ch{j}", *b, *channels[j]) for j, b in enumerate(ch)]
    hn.append(node("D", *D, *desk, "an-desk"))
    horiz = svg(f"0 0 1160 {H}", hp, hn, "arch-hz")

    # ----- dikey: 360 x 900 (gövde hattı x=180)
    T = 180
    Av = (30, 0, 300, 70)
    adv = [(6 + k * 88, 140, 84, 52) for k in range(4)]
    tw = t["arch_text"].split()
    adv_lbl = [("Shell", "CLI"), ("MCP", "stdio"), ("HTTP", "token"), (tw[0], " ".join(tw[1:]))]
    Cv = (30, 262, 300, 70)
    rows = [410, 480, 550]
    chv = []
    for j in range(6):
        col, row = j % 2, j // 2
        x = 4 if col == 0 else 192
        chv.append((x, rows[row] - 26, 164, 52))
    Dv = (30, 640, 300, 80)

    def vcurve(x1, y1, x2, y2):
        m = (y1 + y2) / 2
        return f"M{x1} {y1} C{x1} {m} {x2} {m} {x2} {y2}"

    vp, vn = [], []
    for k, b in enumerate(adv):
        bx = b[0] + b[2] / 2
        vp.append(path(f"a{k}", vcurve(T, Av[1] + Av[3], bx, b[1]), 0))
        vp.append(path(f"b{k}", vcurve(bx, b[1] + b[3], T, Cv[1]), 1))
    for j, b in enumerate(chv):
        y = b[1] + b[3] / 2
        edge = b[0] + b[2] if j % 2 == 0 else b[0]
        vp.append(path(f"c{j}", f"M{T} {Cv[1] + Cv[3]} V{y - 12} Q{T} {y} {T - 12 if j % 2 == 0 else T + 12} {y} H{edge}", 2))
        vp.append(path(f"d{j}", f"M{edge} {y} H{T - 12 if j % 2 == 0 else T + 12} Q{T} {y} {T} {y + 12} V{Dv[1]}", 3))
    vn.append(node("A", *Av, *agent, "an-agent"))
    vn += [node(f"ad{k}", *b, *adv_lbl[k], "an-sm") for k, b in enumerate(adv)]
    vn.append(node("C", *Cv, *core, "an-core"))
    vn += [node(f"ch{j}", *b, *channels[j], "an-sm an-ch") for j, b in enumerate(chv)]
    vn.append(node("D", *Dv, *desk, "an-desk"))
    vert = svg("0 0 360 724", vp, vn, "arch-vt")
    return horiz, vert


# -------------------------------------------------------------------- render
def render(lang: str, st: dict[str, int]) -> str:
    tpl = open(os.path.join(SRC, "page.html"), encoding="utf-8").read()
    ver = version()
    nums = dict(st)
    sep = "," if lang == "en" else "."
    nums["py_lines_fmt"] = f"{st['py_lines']:,}".replace(",", sep)
    inner = {k: str(v) for k, v in nums.items()}
    inner["version"] = ver
    inner["wine_result"] = WINE_RESULT

    def fill(text: str) -> str:
        return re.sub(r"\{\{([a-z0-9_]+)\}\}", lambda m: inner[m.group(1)], text)

    t = {k: fill(v) for k, v in S[lang].items()}
    vals = dict(t)
    vals.update({k: str(v) for k, v in nums.items()})
    vals.update(lang=lang, version=ver, zip_size=size("computer-use-linux.zip"), tgz_size=size("computer-use-linux.tar.gz"),
                contact_url=CONTACT_URL,
                contact_label=CONTACT_LABEL,
                replay_static=REPLAY_CAPTIONS[lang][0])
    vals["replay_json"] = json.dumps({"captions": REPLAY_CAPTIONS[lang], "termMsg": TERM_MSG[lang]},
                                     ensure_ascii=False).replace("</", "<\\/")
    vals["h1_html"] = h1_html(t)
    vals["marquee_html"] = marquee_html(lang)
    vals["arch_svg_h"], vals["arch_svg_v"] = arch_svgs(t)
    vals["plat_matrix"] = plat_matrix(lang, t)
    vals["wine_result"] = WINE_RESULT
    vals["repo_url"] = REPO_URL
    person_id = "https://github.com/m3lonxd#person"
    same_as = [
        "https://github.com/m3lonxd",
        "https://www.youtube.com/@m3lonxd",
        "https://x.com/m3lonxdx",
        "https://kick.com/m3lonxd",
        "https://computeruselinux.vercel.app",
        "https://zenbrowserlite.vercel.app",
        "https://nexguard.duckdns.org",
    ]
    graph = [
        {
            "@type": "Person",
            "@id": person_id,
            "name": "m3lon",
            "alternateName": ["m3lonxd"],
            "url": "https://github.com/m3lonxd",
            "sameAs": same_as,
        },
        {
            "@type": "WebSite",
            "@id": "https://computeruselinux.vercel.app/#website",
            "name": "Computer Use Linux",
            "url": "https://computeruselinux.vercel.app/",
            "inLanguage": ["en", "tr"],
            "publisher": {"@id": person_id},
        },
        {
            "@type": "SoftwareApplication",
            "@id": f"https://computeruselinux.vercel.app{vals['path']}#software",
            "name": "Computer Use Linux",
            "description": t["description"],
            "softwareVersion": ver,
            "operatingSystem": "Linux, Windows, macOS",
            "applicationCategory": "DeveloperApplication",
            "license": "https://opensource.org/licenses/MIT",
            "codeRepository": REPO_URL,
            "url": f"https://computeruselinux.vercel.app{vals['path']}",
            "image": "https://computeruselinux.vercel.app/media/hero.jpg",
            "inLanguage": lang,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
            "author": {"@id": person_id},
        },
    ]
    ld_json = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")
    vals["jsonld"] = f'<script type="application/ld+json">{ld_json}</script>'
    # Önbellek kırıcı: varlığın içeriği değişince adres değişir, tarayıcı eskiyi tutmaz.
    for key, name in (("css_hash", "site.css"), ("js_hash", "site.js")):
        with open(os.path.join(SITE, "assets", name), "rb") as fh:
            vals[key] = hashlib.sha256(fh.read()).hexdigest()[:10]
    # Sahne kare dizisi tek sürümle adreslenir (tüm karelerin özeti): kareler JS'te
    # "<dizin>NNNN.webp?v=<özet>" olarak istenir, poster de aynı adresi kullanır (çift indirme yok).
    seq_dir = os.path.join(SITE, "media", "story-seq", lang)
    seq_h = hashlib.sha256()
    for name in sorted(os.listdir(seq_dir)):
        with open(os.path.join(seq_dir, name), "rb") as fh:
            seq_h.update(name.encode() + fh.read())
    vals["seq_v"] = seq_h.hexdigest()[:10]

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in vals:
            raise KeyError(f"[{lang}] şablonda tanımsız anahtar: {key}")
        v = str(vals[key])
        return v if key in RAW or key in GENERATED_RAW else esc(v, quote=True)

    used = set(re.findall(r"\{\{([a-z0-9_]+)\}\}", tpl))
    out = re.sub(r"\{\{([a-z0-9_]+)\}\}", sub, tpl)
    # Medya dosyaları da içerik özetiyle adreslenir: aynı adla yenilenen bir görsel
    # (ör. hero) tarayıcı önbelleğinden eskisiyle gelmez.
    def media_v(m: re.Match) -> str:
        path = os.path.join(SITE, "media", m.group(2))
        if not os.path.isfile(path):
            raise SystemExit(f"[{lang}] şablondaki medya yok: media/{m.group(2)}")
        with open(path, "rb") as fh:
            return f"{m.group(1)}{m.group(2)}?v={hashlib.sha256(fh.read()).hexdigest()[:10]}"
    out = re.sub(r"((?:\.\./)?media/)([A-Za-z0-9_./-]+\.(?:webp|jpg|jpeg|png|mp4|webm|svg|gif))(?![?\w])",
                 media_v, out)
    # h1a/h1b, h1_html üzerinden; mail_subject, mailto üzerinden kullanılır
    unused = set(S[lang]) - used - {"h1a", "h1b", "arch_agent", "arch_agent_s",
                                     "arch_text", "arch_core", "arch_desk", "arch_alt",
                                     "a_win", "a_ctl", "a_in", "a_term", "a_sh", "a_shot",
                                     "pm_rows", "pm_caption", "pm_cap",
                                     "pm_note_gnome", "pm_note_wine"}
    if unused:
        print(f"[{lang}] kullanılmayan anahtarlar: {sorted(unused)}", file=sys.stderr)
    # Yüzey kartları README tablosuyla aynı sayıda olmalı (sayfadaki sayı kartlarla tutarlı kalsın)
    cards = len(re.findall(r"\bdata-surface\b", tpl))
    if cards != st["surfaces"]:
        raise SystemExit(f"yüzey kartı {cards}, README tablosu {st['surfaces']} satır: eşitleyin")
    return out


def main() -> int:
    missing = set(S["en"]) ^ set(S["tr"])
    if missing:
        raise SystemExit(f"diller arasında eksik anahtar: {sorted(missing)}")
    st = stats()
    targets = {"en": os.path.join(SITE, "index.html"),
               "tr": os.path.join(SITE, "tr", "index.html")}
    for lang, path in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(render(lang, st))
        print(f"yazıldı: {os.path.relpath(path, ROOT)}")
    with open(os.path.join(SITE, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("User-agent: *\nAllow: /\n\nSitemap: https://computeruselinux.vercel.app/sitemap.xml\n")
    today = datetime.date.today().isoformat()
    with open(os.path.join(SITE, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write(f'''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xhtml="http://www.w3.org/1999/xhtml">
  <url>
    <loc>https://computeruselinux.vercel.app/</loc>
    <lastmod>{today}</lastmod>
    <xhtml:link rel="alternate" hreflang="en" href="https://computeruselinux.vercel.app/"/>
    <xhtml:link rel="alternate" hreflang="tr" href="https://computeruselinux.vercel.app/tr/"/>
    <xhtml:link rel="alternate" hreflang="x-default" href="https://computeruselinux.vercel.app/"/>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>https://computeruselinux.vercel.app/tr/</loc>
    <lastmod>{today}</lastmod>
    <xhtml:link rel="alternate" hreflang="en" href="https://computeruselinux.vercel.app/"/>
    <xhtml:link rel="alternate" hreflang="tr" href="https://computeruselinux.vercel.app/tr/"/>
    <xhtml:link rel="alternate" hreflang="x-default" href="https://computeruselinux.vercel.app/"/>
    <changefreq>weekly</changefreq>
    <priority>0.9</priority>
  </url>
</urlset>
''')
    with open(os.path.join(SITE, "llms.txt"), "w", encoding="utf-8") as f:
        f.write(f"""# Computer Use Linux (v{version()})

> Cross-platform desktop and live terminal control for AI agents (CLI, MCP, HTTP, Skill, and local Ollama text loop).

- Website (EN): https://computeruselinux.vercel.app/
- Website (TR): https://computeruselinux.vercel.app/tr/
- Repository: {REPO_URL}
- Security: {REPO_URL}/blob/master/SECURITY.md
- Contributing: {REPO_URL}/blob/master/CONTRIBUTING.md (repository star required before claiming issues or opening external PRs)
- License: MIT
- Author: m3lon (m3lonxd) — https://github.com/m3lonxd · https://www.youtube.com/@m3lonxd

## Core Capabilities
- {st['mcp_tools']} MCP tools (`ToolAnnotations`, `cul_batch`, `cul_tree_page`, `cul_window_move`, `cul_window_resize`, `cul://windows`, `cul://terminals`, `cul://tree/{{ref}}`) over stdio (`mcp>=2` with automatic desktop session env recovery and graceful AT-SPI fallback), {st['cli_cmds']} CLI commands, authenticated HTTP adapter, `.claude-plugin` manifest, and shell skill prompt.
- Identity-proof accessibility snapshot refs (`@sid:eN`) via AT-SPI (Linux), UI Automation (Windows), and AX (macOS preview), with 3 ms fast-path lookup, `STALE_REF` / `AMBIGUOUS_TARGET` safety checks, password masking, readback verification, tree spilling/pagination, and cache invalidation after `click` / `scroll`.
- Background input channels (`delivery="background"`): KDE/GNOME virtual tablet pen/touchscreen without stealing the user's pointer, CDP DevTools, and Hyprland `send_key_state`.
- `drag` supports configurable `button` (`left` / `right` / `middle`) and `steps` across CLI, HTTP, and MCP adapters.
- ~0.1 s per-monitor PipeWire screenshots (`--region`, `--screen`, JPEG/byte-bounded, cursor hiding during capture) with `--from-shot` coordinate mapping when apps publish no UI tree.
- Batched execution (`do ... --after`) returning `+` / `-` / `~` UI diffs to reduce model turns.
- Read and write directly to open terminals (Konsole D-Bus, tmux, kitty, wezterm, GNU screen with `/proc` TTY enrichment, Windows consoles, Terminal.app, iTerm2).
- Parallel `--agent NAME` mode with per-agent daemons, distinct visible cursors, and validated serialized input leasing (`CUL_LEASE_TIMEOUT`).
- Verified across {st['suites']} test suites (36 offline headless CI suites on Python 3.11–3.13 + isolated Wayland/KWin, X11/Xvfb, headless Sway, headless GNOME, and Wine sandboxes) spanning {st['py_lines']} lines of Python.

## Platforms & Compositors
- Linux: KDE Plasma 6 (Wayland RemoteDesktop/ScreenCast portal + KWin), GNOME Shell 48 (bundled Shell extension + AT-SPI), Sway, Hyprland, i3, niri, labwc, X11 (XTEST, EWMH)
- Windows: Win32, SendInput, GDI, UI Automation (tested under Wine 10)
- macOS: Quartz CGEvent, CGWindowList, Accessibility AX (preview)
""")
    print("sayılar: " + ", ".join(f"{k}={v}" for k, v in st.items()) + f", version={version()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
