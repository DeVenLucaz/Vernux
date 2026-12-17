# VERNUX

> **Use your phone terminal in normal everyday English — no need to memorize cryptic commands.**

[![CI](https://github.com/DeVenLucaz/Vernux/actions/workflows/ci.yml/badge.svg)](https://github.com/DeVenLucaz/Vernux/actions/workflows/ci.yml)
[![Status](https://img.shields.io/badge/Status-In%20Development-yellow.svg)]()
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Android%20Termux%20%7C%20Linux%20%7C%20macOS-green.svg)]()
[![Version](https://img.shields.io/badge/Version-v0.9.2-orange.svg)]()
[![Patterns](https://img.shields.io/badge/Patterns-2499%2B-brightgreen.svg)]()
[![Library](https://img.shields.io/badge/Library-747%2B%20commands-blue.svg)]()
[![Recipes](https://img.shields.io/badge/Recipes-10-brightgreen.svg)]()
[![Wiki](https://img.shields.io/badge/Docs-Wiki-blue.svg)](https://github.com/DeVenLucaz/Vernux/wiki)
[![100% Offline](https://img.shields.io/badge/Engine-Pure%20Data%20(100%25%20Offline)-brightgreen.svg)]()
[![Free Forever](https://img.shields.io/badge/Free-Forever-brightgreen.svg)]()

> **🚧 In Development (`v0.9.2`):** VERNUX is actively being built toward `v1.0.0`. `2,499+` built-in tasks, `10` hardened guided setups, beginner explanations, safety checks, and cross-device support already work offline today.

---

## What Does VERNUX Actually Do?

Normally, a terminal (like Termux on Android or Bash on Linux) makes you memorize codes like `cd ~/llamdrop`, `ls -la`, or `df -h`. One typo on a small phone keyboard, and it fails.

**VERNUX replaces hard commands with plain English.** You type what you want in normal words, and VERNUX finds the safe command, runs it, and shows the answer in simple language.

### Normal Terminal vs VERNUX

| What you want to do | Normal terminal command | What you type in VERNUX |
|---|---|---|
| Go inside your `llamdrop` folder | `cd ~/llamdrop` | `open llamdrop` |
| Go back to the previous folder | `cd -` | `go back` |
| See all files inside this folder | `ls -la` | `files` |
| Check how much storage is free | `df -h ~` | `space` |
| Check how much RAM is free | `free -h` | `ram` |
| Copy a folder to phone Downloads | `cp -r llamdrop /sdcard/Download/` | `save llamdrop folder to phone` |
| Find your Wi-Fi / local IP address | `ifconfig \| grep 'inet '` | `what is my ip` |
| Find the biggest folders/files | `du -sh * \| sort -rh \| head -10` | `find large files` |
| Install Python | `pkg install python3 -y` | `install python` |
| Upload a project to GitHub | `git init`, `ssh-keygen`, `git remote`... | `push my project to github` |

### Quick Example Session

```text
Normal terminal:
  $ cd ~/llamdrop && ls -la

Inside VERNUX:
  VERNUX 🟢 ~ ❯ open llamdrop
  VERNUX 🟢 ~/llamdrop ❯ files
  VERNUX 🟢 ~/llamdrop ❯ space
    Storage: 64% used. About 24.5GB free.

  VERNUX 🟢 ~/llamdrop ❯ explain last
    You typed:  space
    Real cmd :  df -h ~
    Piece by piece:
      df    check free disk space
      -h    human-readable sizes (MB/GB)
      ~     your home folder
```

**No AI downloads, no API keys, no internet needed after install.** Starts instantly and is **100% free forever under GPL v3**.

---

## Install

> 💡 **On GitHub mobile or desktop:** Tap the **Copy** icon (**`📋`**) in the top-right corner of any code box below instead of holding and selecting text manually.

**Option 1 — One-line installer** *(recommended — copy and paste into Termux, Linux, or macOS):*

```bash
curl -fsSL https://raw.githubusercontent.com/DeVenLucaz/Vernux/main/install.sh | bash
```

**Option 2 — Direct `git clone`:**

```bash
git clone https://github.com/DeVenLucaz/Vernux.git ~/vernux && bash ~/vernux/install.sh
```

**Option 3 — Direct download links:**
- **Installer script:** [`install.sh`](https://raw.githubusercontent.com/DeVenLucaz/Vernux/main/install.sh)
- **Latest release (`v0.9.2`):** [Release Notes](https://github.com/DeVenLucaz/Vernux/releases/tag/v0.9.2) · [Download `.zip`](https://github.com/DeVenLucaz/Vernux/archive/refs/tags/v0.9.2.zip) · [Download `.tar.gz`](https://github.com/DeVenLucaz/Vernux/archive/refs/tags/v0.9.2.tar.gz) · [Wiki](https://github.com/DeVenLucaz/Vernux/wiki)

What the installer does automatically:
- Installs `python3` and `git` if missing (works on Termux, Ubuntu/Debian, Fedora, Arch, Alpine, and macOS)
- Downloads VERNUX to `~/vernux/`
- Builds the offline database (`2,499` built-in tasks, `10` guided setups, and `747+` command explanations)
- Creates the `vernux` command so you can start it from anywhere
- Optionally lets VERNUX open automatically whenever you start Termux

Then just type:

```bash
vernux
```

---

## Three Modes (Beginner to Expert)

When you run VERNUX the first time, pick the level that fits you:

| Mode | Best for | What happens |
|---|---|---|
| 🟢 **Noob** | Never used a terminal | Simple English only; hides scary commands, summarizes results clearly, confirms before making changes |
| 🟡 **Learner** | Want to learn Linux while working | Shows the real command and explains each part before running it |
| 🔴 **Pro** | Already know terminal commands | Runs fast with minimal prompts; warns only on dangerous commands |

**How to switch modes anytime:**
- Inside VERNUX: type `teach me` or `learn mode` (switches to Learner), `pro mode`, or `simple mode` (back to Noob)
- Outside VERNUX: `vernux config mode learner` (or `noob` / `pro`)

---

## Want to Learn Even in Noob Mode?

You don't have to stay in the dark when using Noob mode:
- Type **`explain last`** (or `what command ran`) after any action to see the exact Linux command VERNUX just ran and what every flag means.
- Type **`explain <anything>`** (like `explain grep`, `explain rg`, or `explain check open ports`) to get an offline beginner explanation — no internet needed.
- Type **`teach me`** whenever you are ready to start seeing commands before they run, and **`simple mode`** to hide them again.

And if you already know some terminal commands (`ls -la`, `git status`, `nano notes.txt`), you can type them directly inside VERNUX too — normal commands and plain English work side by side.

---

## Built-In Guided Setups (Recipes)

For multi-step tasks, say one sentence and VERNUX walks you through step by step:

| Say this | What VERNUX guides you through |
|---|---|
| `push project to github` | Git setup, SSH key creation, linking GitHub, and pushing |
| `setup python dev environment` | Python, pip, virtual environment, starter project |
| `download youtube video` | Installs `yt-dlp` + `ffmpeg` and saves to Downloads |
| `make termux look good` | Installs Zsh, Oh My Zsh, themes, and shortcuts |
| `set up local web server` | Finds your IP and serves your current folder on Wi-Fi |
| `backup termux to sdcard` | Backs up your home folder and packages to Downloads |
| `setup nodejs project` | Sets up Node.js, npm, and a starter Express app |
| `compress and share folder` | Zips a folder and opens Android Share |
| `fix termux storage access` | Checks and fixes storage permission issues |
| `update everything` | Updates system packages, pip, npm, and cleans cache |

---

## Built-In Safety Checks

Before running anything risky, VERNUX checks what the command affects:

| Safety level | Meaning | What VERNUX does |
|---|---|---|
| 🟢 **Safe** | Read-only checks (`files`, `space`, `my ip`) | Runs right away without nagging you |
| 🟡 **Caution** | Creates, edits, installs, or deletes files | Explains what will happen and asks `[y/N]` first in Noob mode |
| 🔴 **Danger** | Harder-to-undo changes | Shows a clear warning and asks confirmation |
| ☠️ **Blocked / No-undo** | Could wipe your phone/system (like `rm -rf /`) | Hard-blocked automatically or requires typing `yes` |

Protected folders like `/sdcard/` and `~/.ssh/` have extra safeguards against accidental deletion.

---

## Fixes Common Phone & Beginner Mistakes Automatically

- **Wrong package names:** `install python` installs `python3`; `install gcc` uses `clang` on Termux (and `gcc` on Ubuntu/Linux); `install youtube-dl` uses `yt-dlp`; `install mysql` uses `mariadb`; `install node` uses `nodejs`.
- **Android gotchas built in:** Ask plain questions like `permission denied sdcard`, `termux stops when screen turns off`, or `authentication failed git push` for clear fixes (including Xiaomi MIUI, OPPO ColorOS, Samsung, Vivo, and Realme battery/storage tips).
- **Helpful extras for phone typing:** If VERNUX isn't sure what you meant, it suggests numbered options you can trigger by typing `1`, `2`, or `3` — and if a command needs a folder/file name (like `make folder`), it prompts you instead of failing.

---

## Works Across Devices

Built primarily for **Termux on Android**, and adapts cleanly to other environments too:
- **Other Android devices / Termux builds:** Automatically falls back between `ifconfig` and `ip addr show`, between `/sdcard/Download` and `~/storage/downloads`, and respects your active `$PREFIX`.
- **Linux (`apt`, `dnf`, `pacman`, `apk`), `proot-distro`, WSL, and macOS (`brew`):** Automatically translates `pkg` commands to your system's package manager, maps Downloads cleanly, and skips Android-only warnings in `vernux doctor`.

---

## Quick Command Reference (Optional)

```bash
vernux                        # start VERNUX
vernux config mode learner    # switch mode (noob / learner / pro)
vernux theme robby            # prompt style (vernux / robby / power / minimal)
vernux shell enable           # start VERNUX automatically when terminal opens
vernux doctor                 # run 20-point health check
vernux update                 # update VERNUX + offline command library
vernux explain grep           # explain a command offline
vernux library search zip     # search 747+ offline command cards
vernux recipes                # list all 10 guided workflows
vernux --version              # show current version
```

Inside VERNUX, put `!` before anything (`!ls`) to force raw shell, or `?` (`?space`) to force plain-English matching.

---

## Requirements

| Requirement | Notes |
|---|---|
| Android (Primary) | Install [Termux from F-Droid](https://f-droid.org/en/packages/com.termux/) (not the outdated Play Store version) |
| Linux / WSL / macOS | Works on Debian, Ubuntu, Fedora, Arch, Alpine, `proot-distro`, WSL, and macOS |
| Python | 3.8+ (`pkg install python3` or system package manager — zero external pip dependencies, tested on Python 3.8–3.13) |
| Storage | ~6 MB core (plus ~5 MB cached tldr download during install) |
| Internet | Needed only for install and `vernux update` — works 100% offline afterward |

---

## Project Status

VERNUX is **in active development (`v0.9.2`)** leading up to `v1.0.0`:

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
| **8** | **Pure Data Engine** | **🚧 Active Development (`v0.9.2`)** |
| 9 | Community & v1.0.0 | 🔄 Planned |

---

## Uninstall

To completely remove VERNUX and its startup hook:

```bash
python3 ~/vernux/vernux.py shell disable 2>/dev/null; rm -rf ~/.vernux ~/vernux "${PREFIX:-/usr}/bin/vernux" ~/.local/bin/vernux
```

---

## Contributing & Community

- **Contributing Guide:** See [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) for setup, coding standards, and pattern guidelines.
- **Recipes & Devices:** Help expand [docs/RECIPES.md](docs/RECIPES.md) or document phone quirks in [docs/DEVICES.md](docs/DEVICES.md).
- **Wiki & Discussions:** Browse the [VERNUX Wiki](https://github.com/DeVenLucaz/Vernux/wiki) or join [GitHub Discussions](https://github.com/DeVenLucaz/Vernux/discussions) for questions and ideas.
- **Code of Conduct & Security:** Please follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and report security vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

---

## Data Sources & Credits

VERNUX's offline knowledge base is built from open-source community projects:
- **[LinuxCommandLibrary](https://github.com/SimonSchubert/LinuxCommandLibrary)** by Simon Schubert (Apache 2.0)
- **[NL2Bash](https://github.com/TellinaTool/nl2bash)** (`TellinaTool/nl2bash`, MIT License, [arxiv.org/abs/1802.08979](https://arxiv.org/abs/1802.08979))
- **[tldr-pages](https://github.com/tldr-pages/tldr)** community cheatsheets (Creative Commons CC0 1.0)

---

## License

GNU General Public License v3.0 — see [LICENSE](LICENSE) for the full legal text.

In plain language:
- ✅ Free to use forever
- ✅ Free to read, modify, and share the source code
- ✅ Modified or redistributed versions must stay open-source under GPL v3 (never closed-source or paywalled inside VERNUX)

*Built by [@DeVenLucaz](https://github.com/DeVenLucaz/)*
