---
name: computer-use-linux
description: >
  See and control this desktop (Linux, Windows or macOS) and the terminals open on it: list every
  window, read a window's UI tree and press buttons by name, take a screenshot
  and click/scroll/drag on it, type text, press shortcuts, and read or type
  into terminals that are already running (other CLI agents, ssh, builds).
  Use when asked to operate a GUI app, check what is on screen, or watch and
  drive another terminal session, and whenever the user asks for something to
  be done on their computer (e.g. "open this site in the browser and look at
  the listings"): do it on the desktop with the visible agent cursor, not by
  writing code. Works from any harness that can run a shell command.
---

# Computer Use Linux

Command: `cul` (= `computer-use-linux`; use the long name if `cul` is missing).
Text output is shortest; add `--json` only when a program parses it.

## Do the task on the desktop, not in code
When the user asks you to do something on their computer ("open sahibinden in
the browser and look at apartments", "send this in Discord", "change this
setting"), do it the way a person would, in front of them. The visible agent
cursor glides to everything you press, so they can watch.
- Use the app that is already open (find it with `cul observe`) or start it
  with `cul launch`. In a browser: `cul key ctrl+l --window win:{...}`, `cul type
  "URL" --window win:{...}`, `cul key Return --window win:{...}`.
- Find what to press with `cul tree --window win:{...} -i` or `cul find`, then
  press it with `cul click <ref>` / `cul click-text "Name"`. Scroll with
  `cul scroll`. Read results from the tree, or `cul screenshot` when the tree
  does not show them.
- Do NOT replace the desktop with code: no curl/wget/requests/web-fetch of the
  page, no headless browser, Playwright, Selenium or site API, no Python or
  shell loops that drive `cul` in the background. A short `cul do` with a few
  known steps is fine.
- Tell the user what you saw in plain words. Fall back to code only when the
  user asks for it or the desktop route is impossible, and say so first.

## Look first
```bash
cul observe        # every window (win:{...}) + every open terminal
cul caps           # what works here; if something needs approval: cul setup
```
Approval: Linux Wayland → user presses **Share** ("Allow restoring" ticked) once.
macOS → allow terminal/Python in Privacy & Security → Accessibility + Screen Recording.
Windows/X11 need none.

## Fewer round trips
Each command is a model turn. Batch what you know, verify once:
```bash
cul do 'click-text "New"' 'fill @s7k2m:e9 "report.txt" --enter' 'wait --element "Saved"' --after
cul click @s7k2m:e4 --after     # act + diff: + new (with refs), - gone, ~ changed
cul click-text "Save"           # find by name + press, one call
cul wait --element "Done" --timeout 15   # not sleep + re-read
```
`do` stops at the first failing step. Refs survive UI changes (matched by identity).

## GUI: structure first, pixels second
```bash
cul tree --window win:{...} -i     # actionable elements only; lines end in ref=@s7k2m:e4
cul tree --root @s7k2m:e3 -i       # one region of a dense app
cul click @s7k2m:e4                # press; user's mouse does not move
cul find "Save" --window win:{...} # name/value search → refs
cul set-text @s7k2m:e9 "text"      # replace a field
```
`tree` omits closed menus and unnamed boxes; scrolled-out content may be missing
(scroll, read again). Before each action the element is re-identified by window,
role, name, ancestors — never position. Unprovable → nothing pressed:
`STALE_REF` / `AMBIGUOUS_TARGET` → new `tree -i`. Disabled element: waits 5 s
(`CUL_WAIT`), then `TIMEOUT`.

Electron/Chromium (Discord, VS Code, Slack, Chrome) show an empty tree unless
started with a flag (`tree` ends with a `#` hint): `cul launch vesktop`,
`cul launch code ~/project`. A running single-instance app ignores it — ask
before closing the user's app.

No tree at all (games, canvas) → pixels:
```bash
cul screenshot                     # active window's monitor; prints PNG path
cul screenshot --window win:{...}  # sharpest; --region X Y W H to zoom; --screen NAME|all
cul click 412 230 --from-shot      # pixels of THAT image; --right | --double
cul scroll 5 --at 600 400          # +down/-up; drag X1 Y1 X2 Y2; both take --from-shot
```
Open the PNG with your image tool. Images cost far more tokens than `tree`:
prefer `tree -i`, and `--region`/`--window` over `--screen all` (unreadable on
several monitors). The user's pointer is restored after each click.

Your own visible pointer (never moves the user's mouse): `cul point <ref>`
(glide + press), `cul cursor X Y`, `cul cursor-hide`.

## Keyboard
```bash
cul type "Merhaba dünya" --window win:{...}   # any language, newlines ok
cul type -- "-rf"                             # text starting with '-'
cul key ctrl+s --window win:{...}             # Return, alt+F4, ctrl+shift+t…
```
`--window` focuses the window in the same command. macOS: `cmd+s`; `ctrl` is Control.

## Terminals on the desktop
```bash
cul terms                              # konsole:… tmux:… wincon:PID terminal:… iterm:…
cul term-read konsole:7891:2           # what it shows now; `program` = foreground app
cul term-send konsole:7891:2 "git status" --enter
cul term-send konsole:7891:2 --key C-c # Enter, C-d, Esc, Up, Tab…
```
Output takes time: poll `term-read` until it settles.

## Your own scratch terminal
```bash
cul run "pytest -q" --session build    # waits; output + exit code
cul screen --session build             # read later (sessions persist)
cul keys C-c --session build
cul cleanup                            # closes only sessions you created
```

## Several agents on one desktop
Give EVERY command `--agent NAME` (or `CUL_AGENT=NAME`): own coloured pointer,
own service, own last screenshot for `--from-shot`, own `run` session.
Reads run in parallel; clicks/keys go one at a time machine-wide. Never
`window … activate` then `type` as two commands — put `--window win:{...}` on
`type`/`key`.

## Failures
Exit `0` ok · `1` error (`--json`: JSON on stdout) · `2` usage · `3` unavailable ·
`run` returns the command's code (`124` timeout).
`STALE_REF`/`AMBIGUOUS_TARGET` → new `tree -i` · `INVALID_REF` → copy the ref
exactly · `TIMEOUT` on `wait` → raise `--timeout` or screenshot · empty tree →
`launch` (Electron) or screenshot + `--from-shot`.

## Rules
- Verify cheaply (`--after`, `term-read`); don't spend a turn per click.
- Keystrokes go to the focused window: use `--window`.
- Closing windows, typing into shells or others' terminals is real and visible:
  say what you are about to do when it matters.
