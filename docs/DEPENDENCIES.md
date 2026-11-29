# Dependencies

<p><strong>English</strong> · <a href="./DEPENDENCIES.tr.md">Türkçe</a></p>

## Linux

Primary target: KDE Plasma 6 (Wayland). Measured on Debian 13,
KWin 6.3.6, xdg-desktop-portal-kde 6.3.5 (2026-10-16). On X11 sessions,
`python3-xlib` uses XTEST + EWMH (no permission prompt); on Sway and Hyprland,
windows use `swaymsg` / `hyprctl` and typing uses `wtype`. On Sway, mouse input needs
no extra packages: Sway IPC (`seat cursor`) moves and clicks, and scroll events use
the wlroots virtual pointer protocol. Screenshots on wlroots use `grim`.

| Capability | What is used | Package (Debian / Arch) | If missing |
|---|---|---|---|
| All windows, focus/close, cursor position | KWin scripting (D-Bus) | Included with KDE | AT-SPI windows only |
| Mouse + keyboard | xdg-desktop-portal RemoteDesktop v2 + ScreenCast | `xdg-desktop-portal-kde`, `pipewire` | `key`/`type`/`click X Y` fail |
| Non-Latin-1 text (ğ ş ı, emoji) | clipboard paste | `wl-clipboard` | Those characters cannot be typed |
| D-Bus access | dbus-python + PyGObject | `python3-dbus python3-gi` / `python-dbus python-gobject` | None of the above work |
| Element tree, click by name | AT-SPI | `gir1.2-atspi-2.0` / `at-spi2-core` | `tree`/`find`/`click REF` fail |
| Open terminals | Konsole D-Bus, tmux | `konsole`, `tmux` | That terminal type is omitted |
| Own terminal sessions | tmux (fallback PTY) | `tmux` | Falls back to PTY |
| Screenshots | spectacle / grim | `spectacle` or `grim` | `screenshot` fails |
| Fast screenshots (~0.2 s) | ScreenCast stream on input daemon (PipeWire) | `gstreamer1.0-pipewire` | Falls back to Screenshot portal / spectacle (~0.5–1.5 s) |
| Cropping / downscaling | Pillow | `python3-pil` / `python-pillow` | Full-resolution images only |
| Visible agent cursor | python-xlib + XWayland | `python3-xlib` | Cursor hidden (clicks still work) |
| MCP adapter | `mcp` ≥ 2 | `pip install mcp` | CLI/HTTP still work |

## Why not wtype / ydotool

- **wtype** requires `zwp_virtual_keyboard_v1`, which KWin does not expose:
  `Compositor does not support the virtual keyboard protocol`.
- **ydotool / dotool** write to `/dev/uinput`, which defaults to `root:root 0600`
  and requires root or a custom udev rule.
- **RemoteDesktop portal** needs no root. The user approves once
  (with "Allow restoring on future sessions" checked). The granted `restore_token`
  is saved to `~/.config/computer-use-linux/portal.json` so future sessions start
  without prompting. Delete that file to revoke permission.

## Accessibility tree

KDE ships with `org.a11y.Status.IsEnabled=false` by default, so Qt apps
(Konsole, Dolphin…) do not publish a tree. `computer-use-linux setup` enables this
setting, and apps launched afterward expose their controls. Firefox-based browsers
publish their tree automatically. Electron/Chromium apps (Discord, VS Code, Slack, Chrome)
only publish a tree when started with `--force-renderer-accessibility`; it cannot be
toggled on at runtime (`ScreenReaderEnabled` and `ACCESSIBILITY_ENABLED` do not take live effect).
`computer-use-linux launch <program>` adds the flag along with Qt/GTK accessibility
env vars, starts the app, and returns the opened window's ref.

## Windows

| Capability | What is used | Setup | If missing |
|---|---|---|---|
| Windows, mouse, keyboard, screenshots | Win32 (ctypes, stdlib) | — | — |
| Element tree, click by name | UI Automation | `comtypes` (installed via pip) | `tree`/`find`/`click REF` fail |
| Open consoles | AttachConsole helper process | python.exe (not in frozen exe) | `terms` unavailable |
| Cropping / downscaling, MCP | Pillow, mcp | `pip install .[all]` | Full-resolution images only / CLI-HTTP |
| Visible agent cursor | layered window (ctypes, stdlib); tokenized 127.0.0.1 TCP daemon | — | — |

Due to UIPI, elevated windows only accept input from a Computer Use Linux process
running with administrator privileges.

## macOS (preview)

| Capability | What is used | Permission | If missing |
|---|---|---|---|
| Mouse, keyboard | Quartz CGEvent (ctypes) | Accessibility | `click`/`key`/`type` fail |
| Windows | CGWindowList + AX | Screen Recording (for titles), Accessibility (for actions) | Window titles return empty |
| Element tree | Accessibility (AXUIElement) | Accessibility | `tree`/`find` fail |
| Screenshots | `screencapture` | Screen Recording | `screenshot` fails |
| Open terminals | Terminal.app / iTerm2 (AppleScript), tmux | Automation (prompted on first use) | `tmux` only |
| Visible agent cursor | NSWindow (ctypes objc, no pyobjc needed) | — | Cursor hidden |

`computer-use-linux setup` triggers the permission prompts. Permissions can be
revoked anytime under System Settings → Privacy & Security.

## GNOME (Mutter) — verified on real GNOME Shell 48.7 (headless, Docker)

- Window list: GNOME has no window-manager channel here, so apps with AT-SPI windows are listed.
- Mouse/keyboard: defaults to the RemoteDesktop portal (GNOME prompts on first use).
  On headless or remotely managed machines, `CUL_INPUT_BACKEND=mutter` selects the
  direct `org.gnome.Mutter.RemoteDesktop` path without a portal prompt (bypasses user confirmation; use deliberately).
- Non-ASCII text (ü, ğ, é…) depends on keyboard layout in Mutter, so it is pasted via clipboard: `wl-clipboard`.
- Screenshots: `gnome-screenshot`, falling back on the Mutter path to `gstreamer1.0-pipewire` + `gstreamer1.0-tools`,
  or the xdg-desktop-portal Screenshot interface on the portal path.
- Tests: `tests/gnome_sandbox.sh python3 tests/test_gnome_sandbox.py` (requires `gnome-shell`,
  `xdg-desktop-portal-gnome`, `python3-dbusmock`; skipped if unavailable).
