# Contributing to VERNUX

Thanks for wanting to make VERNUX better. This guide covers every way to contribute.

---

## Ways to Contribute

### 1. Report a Bug

Use the **[🐛 Bug Report](https://github.com/DeVenLucaz/Vernux/issues/new?template=bug_report.yml)** issue template. Include:
- What you typed
- What VERNUX did
- What you expected
- Your device info (run `vernux doctor` and paste the output)
- Your VERNUX mode (Noob / Learner / Pro)

### 2. Suggest a Pattern

A pattern is a single-command task. If you tried to do something in VERNUX and it said "I don't know how to do that yet", open a **[💡 Feature Request](https://github.com/DeVenLucaz/Vernux/issues/new?template=feature_request.yml)**.

Include:
- What natural language phrase you tried
- What bash command you expected

Good candidates: things you do in Termux or Linux regularly that aren't in the 2,499 built-in patterns.

### 3. Submit a Recipe

A recipe is a multi-step workflow. See [RECIPES.md](RECIPES.md) for the full schema and submission guide.

Recipes are submitted as Pull Requests — add your recipe to `data/recipes.json` under the `recipes` array.

### 4. Add Device Notes

If you've found quirks on your specific device, report them with the **[📱 Device Compatibility Report](https://github.com/DeVenLucaz/Vernux/issues/new?template=device_report.yml)** issue template or add them to [DEVICES.md](DEVICES.md) via Pull Request.

Format:
```
## Brand / Model (e.g. Xiaomi Redmi Note 12)
Android version: 13  
Termux version: 0.118.0

### Issue
Describe what breaks.

### Fix
Describe the exact fix.
```

### 5. Add a Reality Bridge Scenario

Reality Bridge scenarios cover the non-obvious Android/Termux gotchas. If you know a common problem that isn't already covered, add it to `modules/reality_bridge.py` or as a JSON file in `data/universal/reality_bridge/`.

---

## Code Contributions

### Setup

```bash
# Fork the repo on GitHub, then:
git clone https://github.com/YOUR_USERNAME/Vernux.git
cd Vernux
python3 tools/build_db.py    # build data files
python3 vernux.py            # test it works
```

### Making Changes

```bash
git checkout -b your-feature-name
# make changes
python3 -m py_compile vernux.py modules/*.py   # syntax check
python3 tools/build_db.py                       # rebuild data if needed
# test manually
git add .
git commit -m "describe what you changed"
git push origin your-feature-name
# open a Pull Request
```

### Code Standards

- Python 3.8+ compatible (include `from __future__ import annotations` when using type hints; no walrus operator or 3.10+ `match` statements / runtime unions)
- All `.py` files must be syntax-clean (`python3 -m py_compile`) and `install.sh` must pass `bash -n install.sh`
- New patterns need: `id`, `triggers` (3+ phrases), `command`, all three `description_*` fields, `safety`, `category`
- Safety levels set honestly — when in doubt, use `yellow` not `green`
- No external Python dependencies (stdlib only — no pip requirements)

### What the CI Checks

Every pull request and push runs across Python 3.8, 3.10, 3.11, 3.12, and 3.13:
- Installer syntax check (`bash -n install.sh`)
- Python syntax check on all `.py` files (`vernux.py`, `modules/*.py`, `tools/*.py`, `tests/*.py`)
- JSON dataset syntax validation (`patterns.json`, `pkg_cache.json`, `recipes.json`, `reality_bridge/*.json`)
- Full offline unit test suite & Python 3.8+ / schema checks (`python3 -m unittest discover -s tests -v`)
- Minimum count checks (patterns ≥150, recipes ≥10, packages ≥50)
- Zero leftover AI module/model references in runtime code

---

## Architecture Overview

```
vernux.py               Thin entry point, REPL loop, CLI dispatch
modules/
  commands.py           Offline help, explain, library browser, theme/shell/stats/update
  pattern_runner.py     Pattern prep, package advice, safety/confirm, execution
  shell_router.py       Native shell passthrough, ELF/shebang checks, builtins
  config.py             User config (~/.vernux/config.json)
  device.py             Device & platform profiling (RAM, brand, tier, OS)
  matcher.py            Indexed NL → pattern matching engine
  safety.py             Context-aware risk classifier
  executor.py           Command runner + error translation
  mode.py               Noob/Learner/Pro output filtering
  ui.py                 ANSI terminal display
  explainer.py          Offline command dictionary (60+ curated + 747+ library cmds)
  packages.py           Cross-device package name resolution + command adapter
  reality_bridge.py     Android/Termux gotcha scenarios
  recipes.py            Multi-step workflow engine
  notify.py             Long task notices + brand warnings
  context.py            Session state tracking
  theme.py              Oh-My-Zsh-style prompt themes, readline, shell hook
  updater.py            Self-update + offline data refresh
  doctor.py             Health check (20 checks)
data/
  patterns.json         2,499 NL patterns (186 core + 2,313 Termux-filtered tldr tasks)
  pkg_cache.json        62 packages with metadata
  recipes.json          10 built-in recipes
  universal/
    reality_bridge/     Android/Termux scenario JSON files
tests/
  test_vernux.py        Offline unittest suite (36 tests)
tools/
  build_db.py           Data validation + idempotent seed merge
  build_patterns_db.py  Termux-safe tldr-pages & NL2Bash pattern expansion builder
  review_patterns.py    Pattern coverage audit & plain-English noob description tool
  build_library_tldr.py Offline command library builder (747+ commands)
  fetch_library.py      [Legacy Phase 1] Manual LinuxCommandLibrary web fetcher
```

---

## Commit Message Format

```
type: short description

Types: fix, feat, data, docs, refactor, test, chore

Examples:
  fix: matcher not finding check_storage with 'storage left' phrase
  feat: add reality bridge scenario for git push rejected
  data: add 10 new patterns for Node.js ecosystem
  docs: update CONTRIBUTING.md with recipe schema
```

---

## Code of Conduct & Security

Be helpful. Be honest. Be patient with beginners — that's literally what VERNUX is built for. See [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md) and report security vulnerabilities privately via [SECURITY.md](../SECURITY.md).

---

*VERNUX — Built by [@DeVenLucaz](https://github.com/DeVenLucaz)*
