## Summary

<!-- Briefly describe what this PR changes and why. -->

## Type of Change

- [ ] Bug fix
- [ ] New pattern(s) or trigger improvements (`data/patterns.json`)
- [ ] New or updated recipe (`data/recipes.json`)
- [ ] Reality Bridge / device compatibility (`modules/reality_bridge.py` / `docs/DEVICES.md`)
- [ ] Documentation / Wiki sync
- [ ] Refactor / CI / tests

## Checklist

- [ ] Code stays 100% Python stdlib only (zero external pip dependencies)
- [ ] Any new/edited `.py` files stay Python 3.8+ compatible (`from __future__ import annotations` included if using type hints)
- [ ] `python3 -m py_compile vernux.py modules/*.py tools/*.py tests/*.py` passes
- [ ] `python3 -m unittest discover -s tests -v` passes
- [ ] `bash -n install.sh` passes (if `install.sh` changed)
- [ ] Safety levels (`green` / `yellow` / `red`) and beginner descriptions (`description_noob` / `learner` / `pro`) verified
