## Summary

<!-- Briefly describe what this PR changes and why. -->

Fixes #

## Verification

<!-- List the headless CI tests or sandbox suites you ran locally. -->

```bash
env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS python tests/test_smoke.py
```

## Checklist

- [ ] I have starred this repository (required by [`.github/workflows/star-check.yml`](.github/workflows/star-check.yml))
- [ ] Changes target `master` (not `main`) and stay focused on a single issue or improvement
- [ ] Relevant headless unit/logic tests under `tests/` are added or updated and pass
- [ ] Lazy imports in `core/computer_use_linux/__init__.py` and core/adapter separation are preserved
