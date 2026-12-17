# =============================================================================
# modules/theme.py — Oh-My-Zsh-Style Prompt Themes & Permanent Shell Setup
# Version: 0.9.2 | Phase 8 — Pure Data Engine
# =============================================================================

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from modules import ui

INSTALL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERNUX_STATE_DIR = os.path.expanduser("~/.vernux")
HISTORY_FILE = os.path.join(VERNUX_STATE_DIR, "history")
DISABLED_FLAG = os.path.join(VERNUX_STATE_DIR, "shell_disabled")

START_MARKER = "# >>> VERNUX SHELL START >>>"
END_MARKER = "# <<< VERNUX SHELL END <<<"

THEMES = {
    "vernux": {
        "name": "vernux",
        "description": "Signature Vernux theme — mode badge, short path, live git branch, exit status",
    },
    "robby": {
        "name": "robby",
        "description": "Oh My Zsh robbyrussell style — clean arrow, folder name, git status badge",
    },
    "power": {
        "name": "power",
        "description": "Two-line informative prompt — ideal for narrow Android/Termux screens",
    },
    "minimal": {
        "name": "minimal",
        "description": "Clean minimalist prompt — path, git branch, arrow",
    },
}

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


# ---------------------------------------------------------------------------
# Path, git, and readline helpers
# ---------------------------------------------------------------------------

def shorten_path(cwd: str | None = None) -> str:
    """Compress $HOME prefix to ~ for readable mobile prompts."""
    path = cwd or os.getcwd()
    home = os.path.expanduser("~")
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def _has_git_dir(cwd: str) -> bool:
    """Fast pure-Python check for a .git folder in cwd or any ancestor."""
    cur = os.path.abspath(cwd)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent


def get_git_status(cwd: str | None = None) -> tuple[str, bool]:
    """
    Return (branch_name, is_dirty) for cwd, or ("", False) outside git repos.
    Uses tight timeouts so mobile/Termux prompts stay instant.
    """
    target = cwd or os.getcwd()
    if not _has_git_dir(target):
        return "", False

    try:
        br = subprocess.run(
            ["git", "-C", target, "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, timeout=1.2,
        )
        if br.returncode != 0:
            return "", False
        branch = br.stdout.strip()
        if branch == "HEAD":
            sha = subprocess.run(
                ["git", "-C", target, "rev-parse", "--short", "HEAD"],
                capture_output=True, text=True, timeout=0.8,
            )
            branch = sha.stdout.strip() or "detached"
    except Exception:
        return "", False

    dirty = False
    try:
        st = subprocess.run(
            ["git", "-C", target, "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, timeout=1.2,
        )
        dirty = bool(st.stdout.strip()) if st.returncode == 0 else False
    except Exception:
        pass
    return branch, dirty


def wrap_ansi_for_readline(prompt: str) -> str:
    """
    Wrap ANSI escape sequences in readline \\001...\\002 markers so cursor
    column calculations stay exact during arrow-key editing and history recall.
    """
    return _ANSI_RE.sub(lambda m: f"\001{m.group(0)}\002", prompt)


def render_prompt(
    mode: str = "noob",
    theme: str = "vernux",
    cwd: str | None = None,
    last_exit: int = 0,
    for_readline: bool = False,
) -> str:
    """Build an Oh-My-Zsh-inspired prompt string for the Vernux shell."""
    if theme not in THEMES:
        theme = "vernux"

    cur_dir = cwd or os.getcwd()
    short = shorten_path(cur_dir)
    folder_name = os.path.basename(cur_dir.rstrip(os.sep)) or "/"
    if cur_dir == os.path.expanduser("~"):
        folder_name = "~"

    branch, dirty = get_git_status(cur_dir)
    mode_icon = ui.MODE_ICONS.get(mode, "●")
    mode_color = ui.MODE_COLORS.get(mode, ui.GREEN)
    arrow_color = ui.RED if last_exit != 0 else ui.GREEN

    if theme == "robby":
        arrow = f"{arrow_color}{ui.BOLD}➜{ui.RESET}"
        git_part = ""
        if branch:
            dirty_tag = f" {ui.YELLOW}✗{ui.RESET}" if dirty else ""
            git_part = f" {ui.CYAN}git:({ui.RED}{branch}{ui.CYAN}){ui.RESET}{dirty_tag}"
        prompt = f"{arrow}  {ui.CYAN}{ui.BOLD}{folder_name}{ui.RESET}{git_part} {ui.GRAY}[vernux {mode_icon}]{ui.RESET} "

    elif theme == "power":
        git_part = ""
        if branch:
            mark = f" {ui.YELLOW}✗{ui.RESET}" if dirty else f" {ui.GREEN}✔{ui.RESET}"
            git_part = f" {ui.YELLOW}({branch}{mark}{ui.YELLOW}){ui.RESET}"
        err_part = f" {ui.RED}[{last_exit}]{ui.RESET}" if last_exit != 0 else ""
        line1 = f"{ui.CYAN}╭─{ui.RESET} {mode_color}{ui.BOLD}VERNUX {mode_icon}{ui.RESET} {ui.CYAN}{short}{ui.RESET}{git_part}{err_part}"
        line2 = f"{ui.CYAN}╰─{arrow_color}{ui.BOLD}❯{ui.RESET} "
        prompt = f"{line1}\n{line2}"

    elif theme == "minimal":
        git_part = f" {ui.GRAY}({branch}{'*' if dirty else ''}){ui.RESET}" if branch else ""
        prompt = f"{ui.CYAN}{short}{ui.RESET}{git_part} {arrow_color}{ui.BOLD}❯{ui.RESET} "

    else:  # "vernux" default
        git_part = ""
        if branch:
            mark = f"{ui.YELLOW} ✗{ui.RESET}" if dirty else ""
            git_part = f" {ui.YELLOW}({branch}{mark}{ui.YELLOW}){ui.RESET}"
        err_part = f" {ui.RED}✗{ui.RESET}" if last_exit != 0 else ""
        prompt = (
            f"{mode_color}{ui.BOLD}VERNUX {mode_icon}{ui.RESET} "
            f"{ui.CYAN}{short}{ui.RESET}"
            f"{git_part}{err_part} "
            f"{arrow_color}{ui.BOLD}❯{ui.RESET} "
        )

    if for_readline:
        return wrap_ansi_for_readline(prompt)
    return prompt


# ---------------------------------------------------------------------------
# Readline & Tab Completion
# ---------------------------------------------------------------------------

BUILTIN_COMPLETIONS = [
    "help", "doctor", "quick-doctor", "update", "stats", "recipes",
    "library", "explain", "theme", "shell", "exit",
]


def setup_readline(get_cwd_fn=None) -> bool:
    """
    Enable persistent arrow-key history (~/.vernux/history) and tab completion
    for Vernux commands, theme names, and local files/directories.
    """
    try:
        import atexit
        import readline
    except ImportError:
        return False

    os.makedirs(VERNUX_STATE_DIR, exist_ok=True)
    if os.path.exists(HISTORY_FILE):
        try:
            readline.read_history_file(HISTORY_FILE)
        except OSError:
            pass
    readline.set_history_length(500)

    def _save_history():
        try:
            os.makedirs(VERNUX_STATE_DIR, exist_ok=True)
            readline.write_history_file(HISTORY_FILE)
        except OSError:
            pass

    atexit.register(_save_history)

    def _complete(text: str, state: int):
        buf = readline.get_line_buffer()
        cwd = get_cwd_fn() if get_cwd_fn else os.getcwd()
        matches = []

        # Subcommand completions after 'theme ' or 'shell '
        stripped = buf.lstrip()
        if stripped.startswith("theme ") and " " not in stripped[6:]:
            matches = [t for t in THEMES if t.startswith(text)]
        elif stripped.startswith("shell ") and " " not in stripped[6:]:
            matches = [s for s in ("status", "enable", "disable") if s.startswith(text)]
        else:
            # Built-in commands on first word
            if " " not in stripped:
                matches.extend(c for c in BUILTIN_COMPLETIONS if c.startswith(text))

            # File/directory completion relative to cwd (or ~/)
            expanded = os.path.expanduser(text) if text.startswith("~") else text
            search_dir, prefix = os.path.split(expanded)
            if not search_dir:
                actual_dir = cwd
            elif os.path.isabs(search_dir):
                actual_dir = search_dir
            else:
                actual_dir = os.path.join(cwd, search_dir)

            try:
                raw_dir_prefix, _ = os.path.split(text)
                for entry in sorted(os.listdir(actual_dir)):
                    if entry.startswith(prefix):
                        full = os.path.join(actual_dir, entry)
                        suffix = "/" if os.path.isdir(full) else ""
                        cand = f"{raw_dir_prefix}/{entry}{suffix}" if raw_dir_prefix and not raw_dir_prefix.endswith("/") else f"{raw_dir_prefix}{entry}{suffix}"
                        matches.append(cand)
            except OSError:
                pass

        return matches[state] if state < len(matches) else None

    readline.set_completer_delims(" \t\n;")
    readline.set_completer(_complete)
    if "libedit" in (readline.__doc__ or ""):
        readline.parse_and_bind("bind ^I rl_complete")
    else:
        readline.parse_and_bind("tab: complete")

    return True


# ---------------------------------------------------------------------------
# Permanent Shell / Termux Startup Integration (.zshrc / .bashrc)
# ---------------------------------------------------------------------------

def build_shell_hook(vernux_entry: str | None = None) -> str:
    """Build POSIX/Zsh/Bash hook block that launches Vernux on interactive Termux startup."""
    entry = vernux_entry or os.path.join(INSTALL_DIR, "vernux.py")
    lines = [
        START_MARKER,
        'if [ -t 0 ] && [ -t 1 ] && [ -z "${VERNUX_ACTIVE:-}" ] && [ -z "${VERNUX_SKIP:-}" ] && [ ! -f "$HOME/.vernux/shell_disabled" ]; then',
        '  case "$-" in',
        f'    *i*) (export VERNUX_ACTIVE=1; python3 "{entry}") ;;',
        "  esac",
        "fi",
        END_MARKER,
    ]
    return "\n".join(lines)


def _detect_target_rc_files(rc_files: list[str] | None = None) -> list[str]:
    """Return existing ~/.zshrc / ~/.bashrc files (or create primary matching $SHELL)."""
    if rc_files is not None:
        return rc_files

    targets = []
    home = os.path.expanduser("~")
    zshrc = os.path.join(home, ".zshrc")
    bashrc = os.path.join(home, ".bashrc")

    if os.path.exists(zshrc):
        targets.append(zshrc)
    if os.path.exists(bashrc):
        targets.append(bashrc)
    if not targets:
        shell_name = os.path.basename(os.environ.get("SHELL", ""))
        targets.append(zshrc if "zsh" in shell_name else bashrc)
    return targets


def _upsert_hook(content: str, hook: str) -> str:
    """Insert or replace the VERNUX managed block cleanly without touching user lines."""
    pattern = re.compile(
        rf"\n?{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}\n?",
        re.DOTALL,
    )
    cleaned = pattern.sub("\n", content).rstrip()
    if cleaned:
        return f"{cleaned}\n\n{hook}\n"
    return f"{hook}\n"


def _strip_hook(content: str) -> str:
    pattern = re.compile(
        rf"\n?{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}\n?",
        re.DOTALL,
    )
    cleaned = pattern.sub("\n", content).strip()
    return f"{cleaned}\n" if cleaned else ""


def install_shell_integration(rc_files: list[str] | None = None,
                              vernux_entry: str | None = None) -> list[str]:
    """
    Enable Vernux as a permanent always-on Termux shell in Zsh/Bash RC files.
    Returns list of updated file paths.
    """
    if os.path.exists(DISABLED_FLAG):
        try:
            os.remove(DISABLED_FLAG)
        except OSError:
            pass

    hook = build_shell_hook(vernux_entry)
    updated = []
    for rc_path in _detect_target_rc_files(rc_files):
        os.makedirs(os.path.dirname(rc_path), exist_ok=True)
        existing = ""
        if os.path.exists(rc_path):
            existing = Path(rc_path).read_text(encoding="utf-8", errors="replace")
        new_content = _upsert_hook(existing, hook)
        Path(rc_path).write_text(new_content, encoding="utf-8")
        updated.append(rc_path)
    return updated


def remove_shell_integration(rc_files: list[str] | None = None) -> list[str]:
    """Remove Vernux startup hook cleanly from Zsh/Bash RC files."""
    updated = []
    for rc_path in _detect_target_rc_files(rc_files):
        if not os.path.exists(rc_path):
            continue
        existing = Path(rc_path).read_text(encoding="utf-8", errors="replace")
        if START_MARKER not in existing:
            continue
        new_content = _strip_hook(existing)
        Path(rc_path).write_text(new_content, encoding="utf-8")
        updated.append(rc_path)
    return updated


def get_shell_status(rc_files: list[str] | None = None) -> dict:
    """Return current permanent-shell integration status."""
    targets = _detect_target_rc_files(rc_files)
    enabled_files = []
    for rc_path in targets:
        if os.path.exists(rc_path):
            txt = Path(rc_path).read_text(encoding="utf-8", errors="replace")
            if START_MARKER in txt:
                enabled_files.append(rc_path)
    return {
        "enabled": bool(enabled_files) and not os.path.exists(DISABLED_FLAG),
        "hook_present": bool(enabled_files),
        "disabled_flag": os.path.exists(DISABLED_FLAG),
        "files": enabled_files,
        "targets": targets,
    }
