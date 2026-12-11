# VERNUX

> **Turn your Termux or Linux terminal into plain English. Simple words. Clear explanations. Built for phones.**

[![Status](https://img.shields.io/badge/Status-In%20Development-yellow.svg)]()
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Android%20Termux%20%7C%20Linux%20%7C%20macOS-green.svg)]()
[![Version](https://img.shields.io/badge/Version-v0.9.1-orange.svg)]()
[![Patterns](https://img.shields.io/badge/Patterns-152%2B-brightgreen.svg)]()
[![Library](https://img.shields.io/badge/Library-747%2B%20commands-blue.svg)]()
[![Recipes](https://img.shields.io/badge/Recipes-10-brightgreen.svg)]()
[![100% Offline](https://img.shields.io/badge/Engine-Pure%20Data%20(100%25%20Offline)-brightgreen.svg)]()
[![Free Forever](https://img.shields.io/badge/Free-Forever-brightgreen.svg)]()

> **🚧 Active Development (`v0.9.1` — Pre-1.0):** VERNUX is under active development. Core offline execution, beginner phone UX, learning tools, and cross-device portability work today, while new patterns, device quirks, and pre-`v1.0.0` polish continue to evolve.

---

## What is VERNUX?

VERNUX is a free, open-source natural language terminal layer built first for **Termux on Android** and portable across **Linux, WSL, `proot-distro`, and macOS**. Instead of memorizing flags on a small phone keyboard, type normal words — VERNUX finds the command, checks safety and prerequisites, runs it, translates results into plain English, and teaches you as you go.

```
VERNUX 🟢 > files
VERNUX 🟢 > space
VERNUX 🟢 > what is my ip
VERNUX 🟢 > explain last
VERNUX 🟢 > teach me
VERNUX 🟡 > install python
VERNUX 🟡 > push my project to github
VERNUX 🟢 > explain rg
```

**VERNUX will always be completely free. It cannot be sold. The GPL v3 license enforces this permanently.**

---

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/DeVenLucaz/Vernux/main/install.sh | bash
```

That's it. The installer:
- Auto-detects **Termux**, **Linux (`apt`, `dnf`, `pacman`, `apk`)**, **WSL**, or **macOS (`brew`)**
- Checks Python 3.8+ and `git` (and installs them via your package manager if missing)
- Clones VERNUX to `~/vernux/`
- Builds the `152` curated pattern database and `747+` offline command library (`tldr-pages` + Linux Command Library)
- Profiles your device (platform, RAM tier, brand, storage)
- Runs 100% offline with zero AI models or API keys (instant startup)
- Installs the `vernux` command to `$PREFIX/bin` on Termux or `~/.local/bin` on Linux/macOS
- Optional always-on shell hook + Oh-My-Zsh-style prompt themes (`vernux`, `robby`, `power`, `minimal`)

**Requirements:**
- **Android (Primary):** [Termux](https://f-droid.org/en/packages/com.termux/) from F-Droid (not Play Store), Python 3.8+
- **Desktop / WSL / `proot`:** Any Linux or macOS terminal with Python 3.8+ and `git`

---

## Usage

```bash
vernux                        # start VERNUX
vernux shell enable           # open VERNUX permanently when Termux starts
vernux theme robby            # pick prompt theme (vernux / robby / power / minimal)
vernux doctor                 # check your full setup (20 checks)
vernux update                 # update VERNUX + refresh data files
vernux stats                  # session summary
vernux config mode learner    # change mode (noob / learner / pro)
vernux explain grep           # explain any command (offline)
vernux library grep           # full command reference card
vernux library search <term>  # search across 700+ commands
vernux library related grep   # find commands in the same category
vernux library categories     # browse all command categories
vernux recipes                # list all built-in recipes
vernux --version              # show version
```

Once inside VERNUX, mix plain English and real shell commands seamlessly:

```
VERNUX 🟢 ~/projects (main) ❯ install nodejs
VERNUX 🟢 ~/projects (main) ❯ ls -la
VERNUX 🟢 ~/projects (main) ❯ what is chmod
VERNUX 🟢 ~/projects (main) ❯ push my project to github
VERNUX 🟢 ~/projects (main) ❯ !bash
```

### Permanent Termux Shell & Prompt Themes
Make VERNUX feel built into Termux just like Oh My Zsh:
- **`vernux shell enable`** — adds an interactive, recursion-safe hook to `~/.zshrc` / `~/.bashrc` so Termux boots straight into your VERNUX prompt (`exit` anytime drops back to Zsh/Bash, or launch with `VERNUX_SKIP=1 zsh` to bypass once).
- **`vernux theme <name>`** — switch between `vernux`, `robby`, `power`, and `minimal` prompt styles with live git branch/dirty indicators, exit status, arrow-key history, and tab completion.
- **Native command passthrough** — `cd`, `export`, `ls -la`, `git diff`, `nano`, `vim`, pipes (`|`), and `./scripts` execute natively with full TTY and safety checks, while `!<cmd>` forces raw shell and `?<query>` forces VERNUX lookup.

---

## Phone Beginner UX & Learning

Designed for small phone keypads using everyday words (no cryptic terminal jargon or text-speak shortcuts needed):

- **Short everyday phrases:** type `files`, `space`, `ram`, `battery`, `wifi`, `my ip`, `downloads`, `go back`, `make folder`, or `open antigravity` — safe read-only checks run immediately without extra `[y/N]` friction.
- **Plain-English results & quick-picks:** `df`, `free`, `ifconfig`/`ip`, `du`, `grep`, and `find` outputs are summarized in friendly wording in Noob mode; near-miss suggestions can be run by tapping `1`, `2`, or `3`.
- **Interactive prompts & dependency checks:** missing targets (e.g. `make folder`) prompt right away instead of failing, and missing tools (e.g. `termux-api`, `iproute2`, `openssl`) are detected cleanly before running.
- **Learn inside Noob mode anytime:**
  - `explain last` (or `what command ran`) shows the exact command Vernux just executed and breaks down every token/flag piece by piece.
  - `explain <command or phrase>` (e.g. `explain rg`, `explain check open ports`) searches the curated dictionary, `747+` `tldr-pages` entries, and Vernux tasks offline.
  - `teach me` / `learn mode` switches straight into **Learner** (`🟡`) so every command is shown and explained before running; `simple mode` switches back to **Noob** (`🟢`).

---

## Modes

| Mode | Who It's For | What It Shows |
|---|---|---|
| 🟢 **Noob** | Never used a terminal | Plain English by default; `explain last` or `teach me` whenever you want to learn |
| 🟡 **Learner** | Know a little, learning more | Real command + token breakdown shown before running + undo hints |
| 🔴 **Pro** | Know what you're doing | Fast execution, minimal friction, confirmations only for higher-risk actions |

Switch anytime: type `teach me` / `learn mode` / `pro mode` / `simple mode` / `switch mode learner` inside VERNUX, or run `vernux config mode learner` from the shell.

---

## Safety

Every command is classified before it runs:

| Level | Meaning | What Happens |
|---|---|---|
| 🟢 Safe | Read-only or low-risk | Runs (Learner/Pro auto, Noob confirms once) |
| 🟡 Caution | Modifies or removes something | Warning shown, you confirm |
| 🔴 Danger | Irreversible or affects important files | Big warning, consequences explained, you confirm |
| ☠️ No-undo | Could destroy your system | Hard stop — type "yes" explicitly or it won't run |

**Protected paths** (`/sdcard/`, `~/.ssh/`, Termux binaries) are never auto-run with dangerous commands.  
**Hard stops** (rm -rf /, fork bombs, dd to disk) are blocked regardless of mode or confirmation.

---

## Offline Command Library

VERNUX ships with an offline command reference library covering **747+ commands** built from `tldr-pages` and Linux Command Library — no internet or separate reference app needed.

```
VERNUX 🟡 > library grep
VERNUX 🟡 > library search compress files
VERNUX 🟡 > library category network
VERNUX 🟡 > library related curl
VERNUX 🟡 > library categories
```

When you type something VERNUX doesn't recognize as a task, it automatically checks its built-in command dictionary, offline library, and related recipes before offering `1`/`2`/`3` quick-pick pattern hints.

To rebuild the offline library manually if needed:
```bash
python3 tools/build_library_tldr.py
```

---

## Recipes

Recipes are verified multi-step workflows. Say one phrase, VERNUX walks you through everything — installing prerequisites, collecting what it needs, running each step in order.

| Say this | What happens |
|---|---|
| `push project to github` | Full wizard: git init, SSH key, remote, push |
| `setup python dev environment` | Python, pip, venv, project structure |
| `download youtube video` | Install yt-dlp + ffmpeg, download to Downloads |
| `make termux look good` | zsh + Oh My Zsh + theme + useful aliases |
| `set up local web server` | Python HTTP server accessible on your network |
| `backup termux to sdcard` | Full Termux backup → your Downloads folder |
| `setup nodejs project` | Node.js + npm + Express + starter server |
| `compress and share folder` | zip + Android share sheet |
| `fix termux storage access` | Diagnose + fix all storage permission issues |
| `update everything` | pkg upgrade + pip + npm + cleanup |

If a step fails mid-recipe, VERNUX shows exactly what completed and what didn't — you don't start over.

---

## Offline Help

VERNUX can explain any bash command, fully offline:

```
VERNUX 🟡 > what is grep
VERNUX 🟡 > explain chmod
VERNUX 🟡 > how does git stash work
VERNUX 🟡 > explain search download
```

Explanation lookup uses a two-layer offline system:
1. **Built-in dictionary** — 60+ Termux-curated entries with full noob/learner/pro depth
2. **Offline library** — 700+ commands from Linux Command Library + tldr-pages (built at install)

---

## Reality Bridge

VERNUX knows about the non-obvious things that break Termux beginners — the gaps between "what Linux docs say" and "what actually happens on Android."

Type a problem in plain English and VERNUX explains the fix:

```
VERNUX 🟢 > permission denied sdcard
VERNUX 🟢 > authentication failed git push  
VERNUX 🟢 > termux stops when screen turns off
VERNUX 🟢 > package not found
VERNUX 🟢 > how do i run a bash script
```

Includes brand-specific notes for Xiaomi (MIUI), OPPO (ColorOS), Samsung, Vivo, and Realme.

---

## Package Intelligence

VERNUX silently fixes wrong package names before installing:

| You type | VERNUX uses |
|---|---|
| `install python` | `pkg install python3` |
| `install node` | `pkg install nodejs` |
| `install gcc` | `pkg install clang` (Termux uses clang) |
| `install mysql` | `pkg install mariadb` |
| `install sudo` | `pkg install tsu` |
| `install youtube-dl` | `pkg install yt-dlp` (youtube-dl is abandoned) |
| `install screen` | `pkg install tmux` |

On low-RAM devices, VERNUX warns before installing heavy packages and suggests lighter alternatives.

---

## Cross-Device Compatibility

VERNUX keeps full Android/Termux intelligence while adapting cleanly to other devices:
- **Other Android / Termux builds:** falls back between `ifconfig` and `ip addr show`, between `/sdcard/Download` and `~/storage/downloads`, and respects custom `$PREFIX` locations for backups and binaries.
- **Linux (`apt`, `dnf`, `pacman`, `apk`), `proot-distro`, WSL, and macOS (`brew`):** auto-detects the host OS and package manager, translates `pkg` commands automatically, maps `/sdcard/Download` to `~/Downloads`, falls back to `sysctl`/`vm_stat` on macOS, and avoids false Android warnings in `vernux doctor`.

---

## Requirements

| Requirement | Notes |
|---|---|
| Android (Termux) | Install [Termux from F-Droid](https://f-droid.org/en/packages/com.termux/) — NOT Google Play Store |
| Linux / WSL / macOS | Works on Debian, Ubuntu, Fedora, Arch, Alpine, `proot-distro`, WSL, and macOS |
| Python | 3.8+ (`pkg install python3` or OS package manager; stdlib only — zero pip dependencies) |
| Storage | ~20MB for VERNUX + offline command library |
| Internet | Only for install and `vernux update` — runs 100% offline after |

---

## Project Status

VERNUX is **in active development** on the `v0.9.x` Pure Data Engine series leading up to `v1.0.0`:

| Phase | Name | Status |
|---|---|---|
| 0 | Foundation | ✅ Complete |
| 1 | Core Engine | ✅ Complete |
| 2 | Knowledge Base | ✅ Complete |
| 3 | Recipes | ✅ Complete |
| 4 | Local AI | ♻️ Retired in v0.9.0 |
| 5 | Polish & Release | ✅ Complete |
| 6 | Library Enrichment | ✅ Complete (v0.7.x) |
| 7 | Unified AI Backend | ♻️ Retired in v0.9.0 |
| **8** | **Pure Data Engine** | **🚧 Active Development (`v0.9.1`)** |
| 9 | Community & v1.0.0 | 🔄 Planned |

---

## Contributing

See [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) for the full guide.

The easiest ways to contribute:
- **Recipes** — submit a multi-step workflow via the recipe submission issue template
- **Device notes** — report Termux quirks on your specific device in [docs/DEVICES.md](docs/DEVICES.md)
- **Bug reports** — use the bug report issue template
- **Pattern suggestions** — open a feature request for tasks not yet covered

---

## Data Sources & Credits

VERNUX's offline knowledge base is built from the following open-source projects. We are grateful to their contributors.

### Linux Command Library
> Command reference data used in `data/library.json` and `modules/explainer.py`

- **Source:** [LinuxCommandLibrary](https://github.com/SimonSchubert/LinuxCommandLibrary) by Simon Schubert
- **License:** Apache License 2.0
- **What we use:** Command descriptions, synopsis, and usage examples for 500+ Linux commands, fetched and converted to Vernux's offline format by `tools/fetch_library.py`
- **Note:** Man page content within the app retains its original copyright per command author

### NL2Bash Corpus
> Natural language → command pairs used to generate trigger phrases in `data/patterns.json`

- **Source:** [TellinaTool/nl2bash](https://github.com/TellinaTool/nl2bash) — Xi Victoria Lin, Chenglong Wang, Derry Wijaya, Luke Zettlemoyer (University of Washington)
- **License:** MIT License (dataset in `data/bash/` is separately MIT licensed)
- **Paper:** *NL2Bash: A Corpus and Semantic Parser for Natural Language Interface to the Linux Operating System* — [arxiv.org/abs/1802.08979](https://arxiv.org/abs/1802.08979)
- **What we use:** English descriptions from `all.nl` paired with bash commands from `all.cm`. Filtered to Termux-relevant commands, cleaned, and converted to trigger phrases by `tools/build_patterns_db.py`

### tldr-pages
> Community cheatsheets used to generate trigger phrases and to expand the offline command library in `data/library.json`

- **Source:** [tldr-pages/tldr](https://github.com/tldr-pages/tldr) — community-maintained
- **License:** [Creative Commons CC0 1.0 Universal](https://github.com/tldr-pages/tldr/blob/main/LICENSE.md) (public domain dedication)
- **What we use:**
  - Example descriptions from `pages/android/`, `pages/linux/`, and `pages/common/` — converted to trigger phrases and learner descriptions by `tools/build_patterns_db.py`
  - Command descriptions and examples from all three platforms — converted to VERNUX's offline library format by `tools/build_library_tldr.py`, filling gaps not covered by LinuxCommandLibrary. tldr entries add 200+ additional commands including git subcommands, termux-specific tools, and modern CLI utilities.
- **Contributors:** [tldr-pages contributors](https://github.com/tldr-pages/tldr/graphs/contributors)

---

## License

GNU General Public License v3.0 — see [LICENSE](LICENSE)

VERNUX is free. It will always be free. Modified versions must stay free and open-source under GPL v3.

---

*Built by [@DeVenLucaz](https://github.com/DeVenLucaz/)*  
*If VERNUX helped you, star the repo and share it with someone who needs it.*
