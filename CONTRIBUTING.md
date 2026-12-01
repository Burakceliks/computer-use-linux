# Contributing to Computer Use Linux

Thank you for contributing to Computer Use Linux. All pull requests target the `master` branch.

## Before You Contribute (Star Requirement)

Before requesting assignment on an issue or opening a pull request, please **star this repository** on GitHub.

- **Claiming an issue:** Issue claims are verified against repository stargazers before assignment. Star the repo first, then comment on the issue with a brief summary of your approach.
- **Pull requests:** External pull requests are automatically checked by [`.github/workflows/star-check.yml`](.github/workflows/star-check.yml) (`star-check`).

## Development Setup

Computer Use Linux requires **Python 3.9+** (CI runs on Python 3.11, 3.12, and 3.13).

### Editable Install

Clone the repository and install it in editable mode with all optional dependencies (`pillow` for image cropping/resizing and `mcp` for the MCP server):

```bash
git clone https://github.com/m3lonxd/computer-use-linux
cd computer-use-linux
python -m pip install --upgrade pip
python -m pip install -e ".[all]"
```

Notes:
- On Linux, `tmux` is used by terminal tests and `backends/tui.py` (`sudo apt-get install -y tmux` on Debian/Ubuntu; see [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) for full OS packages).
- If you rely on distro-packaged `python3-dbus` or `python3-gi` (AT-SPI / PipeWire / portal tests against a real desktop), create your virtual environment with `--system-site-packages` (e.g. `python -m venv --system-site-packages .venv`).

## Running Headless Tests

The CI workflow ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the headless suite with `DISPLAY`, `WAYLAND_DISPLAY`, and `DBUS_SESSION_BUS_ADDRESS` unset so tests exercise mocks and logic without touching a live desktop session:

```bash
set -euo pipefail
for t in \
  test_smoke.py \
  test_snapshot.py \
  test_frame.py \
  test_input_logic.py \
  test_agents.py \
  test_acceptance.py \
  test_http.py \
  test_wlroots_fake.py \
  test_macos_logic.py \
  test_cursor_theme.py \
  test_cursor_feedback.py \
  test_cursor_daemon.py \
  test_cursor_macos.py \
  test_gnome_logic.py \
  test_models.py \
  test_trace.py \
  test_lease.py \
  test_agent_identity.py \
  test_png_helpers.py \
  test_launch_helpers.py \
  test_terminals_logic.py \
  test_tui_backend.py \
  test_platform_base.py \
  test_desktop_scope.py \
  test_cli_parser.py \
  test_agent_loop.py \
  test_http_server_edges.py \
  test_kwin_logic.py \
  test_install_script.py \
  test_mcp_server.py \
  test_speed.py; do
  echo "=== Running tests/$t ==="
  env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python "tests/$t"
done
```

To run a single test file during development:

```bash
env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python tests/test_input_logic.py
```

For full sandboxed compositor and GUI integration tests (isolated `Xvfb`, Sway, GNOME, Wayland portal, and Wine environments), run:

```bash
tests/run_all.sh
```

## Architecture & Package Layout

`pyproject.toml` maps `core/computer_use_linux` to the `computer_use_linux` package and `adapters/` to `computer_use_linux_adapters`:

- **`core/computer_use_linux/`** — Shared desktop automation core (transport-agnostic):
  - `desktop.py`: `ComputerUseLinux` facade (lazily exported via PEP 562 in `__init__.py`), action `_scope()` / `_forget()` cache lifecycle, `do`-style batching, `--after` diffs, and `wait` polling.
  - `snapshot.py`, `models.py`, `lease.py`, `trace.py`, `agent.py`, `terminals.py`, `launch.py`, `kwin.py`, `portal_input.py`, `gnome_shot.py`: Snapshot ref identity proof, cross-agent input serialization, timing traces, window/terminal helpers, and Wayland portal/KWin integrations.
  - `agent_cursor.py`, `cursor_theme.py`, `xcursor.py`, `wincursor.py`, `maccursor.py`: Visible click-through agent cursor rendering and daemon transport.
  - `backends/`: Accessibility and terminal backends (`gui.py` AT-SPI on Linux, `uia.py` UI Automation on Windows, `ax.py` Accessibility on macOS, `tui.py` managed `tmux`/PTY sessions).
  - `platforms/`: OS and compositor implementations of `Desktop` in `platforms/base.py` (`linux.py`, `x11.py`, `wlroots.py`, `windows.py`, `macos.py`, `_png.py`, `_wincon.py`).
- **`adapters/`** — Agent-facing interfaces wrapping `core/`:
  - `adapters/cli/`: `computer_use_linux_cli.py` (`computer-use-linux` / `cul` CLI and its Linux UNIX-socket background service) and `agent_loop.py` (`computer-use-linux-agent`).
  - `adapters/http/`: `server.py` (`computer-use-linux-http` stdlib HTTP API server).
  - `adapters/mcp/`: `server.py` (`computer-use-linux-mcp` MCP server).
  - `adapters/skill/`: `computer-use-linux.md` bundled shell-harness instructions.

Keep platform and accessibility logic inside `core/computer_use_linux/` and keep argument parsing, protocol framing, and tool schemas in `adapters/`. Also preserve lazy imports in `core/computer_use_linux/__init__.py` so lightweight helper processes (such as `agent_cursor.py`) do not pull in the full desktop stack.

## Pull Request Standards

- **Star requirement:** External pull requests must come from an account that has starred this repository ([`.github/workflows/star-check.yml`](.github/workflows/star-check.yml)).
- **Target branch:** Open all PRs against `master` (not `main`).
- **Focused, atomic changes:** Keep each PR scoped to a single bug fix, feature, or documentation update.
- **Regression tests:** Add or update unit/logic tests under `tests/` for every behavioral fix or new feature, and verify all affected headless test scripts pass.
- **Commit & PR conventions:** Use clear prefixes (`fix:`, `feat:`, `docs:`, etc.) and reference related issues (e.g., `Fixes #123`) in the PR description when applicable.
- **Security issues:** Do not report vulnerabilities in public PRs or issues; follow [SECURITY.md](SECURITY.md).
