#!/usr/bin/env bash
# Tüm testler. Girdi enjeksiyonu yapan testler yalnızca izole sandbox'ta koşar;
# gerçek masaüstünde yalnızca salt-okuma testleri çalışır.
set -u
cd "$(dirname "$0")/.."
fail=0
# 77 = gereken bileşimci/araç yok, test atlandı (başarısızlık sayılmaz)
run() {
    echo; echo "▶ $1"; shift
    "$@" 2>&1 | grep -E '✓|✗|⊘|SONUÇ|SNAPSHOT|KABUL|SANDBOX|MCP:|HTTP:|WLROOTS|WINDOWS|MACOS|PLATFORM|İMLEÇ|ELECTRON|SWAY|GNOME|DAEMON|KARE|GİRİŞ|AJANLAR|HIZ|ATSPI|atlandı|Ran [0-9]+ tests|^OK$|^FAILED'
    local rc=${PIPESTATUS[0]}
    [[ $rc -eq 0 || $rc -eq 77 ]] || fail=1
}
run "duman (salt okuma)"        python3 tests/test_smoke.py
run "anlık görüntü ref + kira (sahte)"  python3 tests/test_snapshot.py
run "ekran yayını karesi (sahte)"  python3 tests/test_frame.py
run "giriş yedekleri + ajan kimliği (sahte)"  python3 tests/test_input_logic.py
run "paralel ajanlar (sahte)"  python3 tests/test_agents.py
run "kabul (salt okuma)"        python3 tests/test_acceptance.py
run "MCP stdio (salt okuma)"    python3 tests/test_mcp_stdio.py
run "HTTP güvenlik (salt okuma)" python3 tests/test_http.py
run "hız: servis, do, tmux, ajan döngüsü"  python3 tests/test_speed.py
run "Sway/Hyprland (sahte IPC)"  python3 tests/test_wlroots_fake.py
run "macOS mantık (sahte Quartz)"  python3 tests/test_macos_logic.py
run "X11 — Xvfb sandbox"        tests/x11_sandbox.sh python3 tests/test_x11_sandbox.py
run "AT-SPI hızlı yol — Xvfb + GTK"  tests/x11_sandbox.sh python3 tests/test_atspi_fast.py
run "imleç teması (sahte tema)"    python3 tests/test_cursor_theme.py
run "ajan imleci — eylem geri bildirimi"  python3 tests/test_cursor_feedback.py
run "ajan imleci — daemon/taşıma"  python3 tests/test_cursor_daemon.py
run "ajan imleci — macOS (sahte objc)"  python3 tests/test_cursor_macos.py
run "ajan imleci — boyama (birim)"  python3 tests/test_cursor_tint.py
run "ajan imleci — Xvfb"         tests/x11_sandbox.sh python3 tests/test_cursor_x11.py
if [[ -f "$HOME/.cache/computer-use-linux-wine/python/python.exe" ]]; then
    run "Windows — Wine"            tests/wine/run.sh tests/test_windows_wine.py
    run "ajan imleci — Wine"        tests/wine/run.sh tests/test_cursor_wine.py
else
    echo; echo "▶ Windows — Wine"; echo "  ⊘ Wine kurulu değil (tests/wine/setup.sh) — atlandı"
fi
run "giriş — sandbox"           tests/sandbox.sh python3 tests/test_input_sandbox.py
run "CLI uçtan uca — sandbox"   tests/sandbox.sh bash -c 'cd tests && python3 test_cli_sandbox.py'
run "gerçek Sway — başsız"      tests/sway_sandbox.sh python3 tests/test_sway_sandbox.py
run "GNOME mantık (sahte D-Bus)"   python3 tests/test_gnome_logic.py
run "veri modelleri (birim)"       env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_models.py
run "izleme/trace (birim)"         env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_trace.py
run "giriş kirası (birim)"         env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_lease.py
run "ajan kimliği (birim)"         env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_agent_identity.py
run "PNG yardımcıları (birim)"     env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_png_helpers.py
run "başlatma yardımcıları (birim)" env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_launch_helpers.py
run "terminal mantığı (birim)"     env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_terminals_logic.py
run "TUI arka ucu (birim)"         env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_tui_backend.py
run "platform tabanı (birim)"      env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_platform_base.py
run "masaüstü kapsamı (birim)"     env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_desktop_scope.py
run "CLI ayrıştırıcı (birim)"      env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_cli_parser.py
run "ajan döngüsü (birim)"         env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_agent_loop.py
run "HTTP sınır durumları (birim)" env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_http_server_edges.py
run "KWin mantığı (birim)"         env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_kwin_logic.py
run "kurulum betikleri (sözdizim)" env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_install_script.py
run "MCP sunucusu (birim)"         env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_mcp_server.py
run "AT-SPI sertleştirme (birim)"      env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_atspi_hardening.py
run "ek bileşimciler (birim)"          env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_compositors_extra.py
run "ek terminaller (birim)"           env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_terminals_extra.py
run "arka plan girdi (birim)"          env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_background_input.py
run "ekran görüntüsü ve imleç (birim)" env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python3 tests/test_screenshot_and_cursor_hide.py
run "gerçek GNOME — başsız"    tests/gnome_sandbox.sh python3 tests/test_gnome_sandbox.py
run "Electron — sandbox"        tests/sandbox.sh bash -c 'cd tests && python3 test_electron_sandbox.py'
echo; [[ $fail -eq 0 ]] && echo "TÜMÜ GEÇTİ" || echo "BAŞARISIZ TEST VAR"
exit $fail
