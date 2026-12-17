# =============================================================================
# modules/safety.py — Context-Aware Risk Classifier
# Version: 0.2.0 | Phase 1 — Core Engine
# =============================================================================

from __future__ import annotations

import re
import shlex

# ---------------------------------------------------------------------------
# Protected paths — never auto-run danger commands on these
# ---------------------------------------------------------------------------
PROTECTED_PATHS = [
    "/sdcard/",
    "/storage/",
    "~/.ssh/",
    "/data/data/com.termux/files/usr/",
    "/system/",
    "/proc/",
    "/dev/",
]

# ---------------------------------------------------------------------------
# Hard-stop patterns — NEVER run, regardless of mode or context
# ---------------------------------------------------------------------------
HARD_STOP_PATTERNS = [
    r"rm\s+-rf\s+/\s*$",          # rm -rf /
    r"rm\s+-rf\s+/\s+",           # rm -rf / with trailing stuff
    r"rm\s+--no-preserve-root",   # rm --no-preserve-root
    r":\(\)\{.*\};",               # fork bomb
    r">\s*/dev/sda",              # overwrite disk
    r"dd\s+.*of=/dev/[a-z]+\b",  # dd to raw device
    r"mkfs\.",                     # format filesystem
    r"chmod\s+-R\s+777\s+/",     # chmod 777 root
]

# ---------------------------------------------------------------------------
# Pattern-based classification
# ---------------------------------------------------------------------------

# (regex_pattern, safety_level, reversible)
DANGER_RULES = [
    # Hard danger — irreversible data loss
    (r"\brm\b.*-[rf]+.*(/sdcard|/storage|~/|~\s*$)", "red",    False),
    (r"\brm\s+-rf\b",                                  "red",    False),
    (r"\bdd\b.*\bif=",                                 "red",    False),
    (r"\bshred\b",                                     "red",    False),
    (r"\btruncate\b",                                  "red",    False),

    # Caution — potentially risky but often routine
    (r"\bgit\s+push\b",                                "yellow", False),
    (r"\bgit\s+reset\s+--hard\b",                      "red",    False),
    (r"\bgit\s+clean\b.*-[a-zA-Z]*[fd]",               "red",    False),
    (r"\brm\b",                                        "yellow", False),
    (r"\bmv\b",                                        "yellow", True),
    (r"\bchmod\b",                                     "yellow", True),
    (r"\bchown\b",                                     "yellow", True),
    (r"\bkill(all)?\b",                                "yellow", False),
    (r"\bpkill\b",                                     "yellow", False),
    (r"\bpkg\s+(uninstall|remove)\b",                  "yellow", True),
    (r"\bssh-keygen\b",                                "yellow", True),
    (r"\bcurl\b.*\|\s*bash",                           "yellow", False),
    (r"\bwget\b.*\|\s*bash",                           "yellow", False),
]

# Commands that are always safe regardless
SAFE_COMMANDS = {
    "ls", "pwd", "cd", "cat", "echo", "grep", "find", "which",
    "whoami", "uname", "date", "cal", "free", "df", "du",
    "ping", "curl", "wget", "git", "pkg", "pip", "python3",
    "node", "npm", "zip", "unzip", "tar", "clear", "history",
    "ps", "top", "htop", "man", "help", "nano", "vim",
}

# Dev-workflow commands that should have reduced risk in project context
DEV_WORKFLOW_PATTERNS = [
    r"\brm\s+-rf\s+\./build\b",
    r"\brm\s+-rf\s+\./dist\b",
    r"\brm\s+-rf\s+\./node_modules\b",
    r"\brm\s+-rf\s+\./__pycache__\b",
    r"\brm\s+-rf\s+\./\.pytest_cache\b",
]


# ---------------------------------------------------------------------------
# Core classification logic
# ---------------------------------------------------------------------------

def _is_hard_stop(command: str) -> bool:
    for pattern in HARD_STOP_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return True
    return False


def _hits_protected_path(command: str) -> bool:
    for path in PROTECTED_PATHS:
        if path in command:
            return True
    return False


def _is_dev_workflow(command: str) -> bool:
    for pattern in DEV_WORKFLOW_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return True
    return False


def _base_classify(command: str) -> tuple[str, bool]:
    """
    Returns (safety_level, reversible) based on pattern rules.
    """
    for pattern, level, reversible in DANGER_RULES:
        if re.search(pattern, command, re.IGNORECASE):
            return level, reversible
    return "green", True


def classify(command: str, context: dict = None) -> dict:
    """
    Context-aware safety classification.

    context keys (all optional):
      vernux_created_files: set of paths VERNUX created this session
      cwd: current working directory

    Returns:
      {
        level:      "green" | "yellow" | "red" | "skull"
        reversible: bool
        reason:     str  — plain English explanation
        hard_stop:  bool — True means we refuse to run, no override
      }
    """
    if context is None:
        context = {}

    # --- Hard stop check first (no override possible) ---
    if _is_hard_stop(command):
        return {
            "level":      "skull",
            "reversible": False,
            "reason":     "This command could permanently destroy your system. It will not run.",
            "hard_stop":  True,
        }

    # --- Base classification from patterns ---
    level, reversible = _base_classify(command)

    # --- Context adjustments ---

    # Dev workflow: rm -rf ./build etc → downgrade from red to yellow
    if level == "red" and _is_dev_workflow(command):
        level = "yellow"
        reason = "Removing a build/cache folder — standard dev workflow."
    elif level == "red" and _hits_protected_path(command):
        # Hitting protected path + red = skull
        level = "skull"
        reversible = False
        reason = f"This would permanently delete files from a protected location."
    elif level == "red":
        reason = "This permanently deletes files. There is no undo."
    elif level == "yellow" and _hits_protected_path(command):
        # Caution command on protected path → escalate to red
        level = "red"
        reversible = False
        reason = f"This affects a protected location on your device."
    elif level == "yellow":
        reason = "This command modifies or removes something. Double-check before running."
    else:
        reason = ""

    # VERNUX-created file check: if the file was created by VERNUX, lower risk
    created = context.get("vernux_created_files", set())
    if created and level in ("red", "yellow"):
        for f in created:
            if f in command:
                level = "yellow" if level == "red" else "green"
                reason += " (VERNUX created this file.)"
                break

    return {
        "level":      level,
        "reversible": reversible,
        "reason":     reason,
        "hard_stop":  False,
    }


def _split_unquoted_pipes(command: str) -> list[str] | None:
    """
    Split command on unquoted pipes '|'.
    Returns None if any redirection, command chaining, or subshell operator is present.
    """
    if not command or not command.strip():
        return None

    segments = []
    cur = []
    quote = None
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                cur.append(ch)
                cur.append(command[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            elif quote == '"' and ch == "$" and i + 1 < n and command[i + 1] == "(":
                return None
            elif quote == '"' and ch == "`":
                return None
            cur.append(ch)
        else:
            if ch in ("'", '"'):
                quote = ch
                cur.append(ch)
            elif ch in (">", "<", ";", "&", "`"):
                return None
            elif ch == "$" and i + 1 < n and command[i + 1] == "(":
                return None
            elif ch == "|":
                if i + 1 < n and command[i + 1] == "|":
                    return None
                seg = "".join(cur).strip()
                if not seg:
                    return None
                segments.append(seg)
                cur = []
            else:
                cur.append(ch)
        i += 1

    if quote:
        return None
    tail = "".join(cur).strip()
    if not tail:
        return None
    segments.append(tail)
    return segments


_SIMPLE_READ_ONLY_CMDS = {
    "ls", "pwd", "df", "free", "cat", "head", "wc", "du", "which",
    "whoami", "uname", "uptime", "date", "cal", "ps", "jobs", "env",
    "lsof", "ss", "ifconfig", "uniq", "grep", "sha256sum", "sha1sum", "md5sum",
    "diff", "base64", "termux-battery-status", "termux-clipboard-get",
    "termux-info", "termux-wifi-connectioninfo", "termux-telephony-deviceinfo",
    "cd", "history", "echo", "stat", "file", "tree", "realpath", "dirname",
    "basename", "hostname", "id", "printenv", "lscpu", "getprop", "cut",
    "tr", "rev", "fold", "fmt", "strings",
}


def _is_segment_read_only(segment: str) -> bool:
    """Return True if a single pipeline segment is strictly non-mutating and non-blocking."""
    try:
        tokens = shlex.split(segment)
    except ValueError:
        return False
    if not tokens:
        return False

    cmd = tokens[0].lower()
    args = tokens[1:]
    args_low = [a.lower() for a in args]

    if cmd in _SIMPLE_READ_ONLY_CMDS:
        return True
    if cmd == "command":
        return len(args_low) >= 2 and args_low[0] == "-v"
    if cmd == "tail":
        return not any(a in ("-f", "--follow") or a.startswith("-f") for a in args_low)
    if cmd == "sort":
        return not any(a == "-o" or a.startswith("--output") for a in args_low)
    if cmd == "ping":
        return any(a == "-c" or a.startswith("-c") for a in args_low)
    if cmd == "find":
        return not any(
            a in ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf")
            for a in args_low
        )
    if cmd == "fd":
        return not any(
            a in ("-x", "-X", "--exec", "--exec-batch") or a.startswith(("--exec=", "--exec-batch="))
            for a in args_low
        )
    if cmd == "rg":
        return not any(a == "--pre" or a.startswith("--pre=") for a in args_low)
    if cmd == "ip":
        return (
            bool(args_low)
            and args_low[0] in ("addr", "a", "link", "route", "r")
            and not any(a in ("add", "del", "delete", "set", "change", "replace", "flush") for a in args_low)
        )
    if cmd == "unzip":
        return "-l" in args_low
    if cmd == "pkg":
        return bool(args_low) and args_low[0] in ("search", "show", "list-installed")
    if cmd in ("pip", "pip3"):
        return bool(args_low) and args_low[0] in ("list", "show", "freeze")
    if cmd in ("python", "python3"):
        if args_low in (["--version"], ["-v"]):
            return True
        return len(args_low) == 3 and args_low[:2] == ["-m", "json.tool"]
    if cmd in ("node", "nodejs"):
        return args_low in (["-v"], ["--version"])
    if cmd == "npm":
        return bool(args_low) and args_low[0] in ("list", "ls")
    if cmd == "git":
        if not args_low:
            return False
        sub = args_low[0]
        if sub in ("status", "log", "diff", "show", "--version"):
            return True
        if sub == "branch":
            return not any(a in ("-d", "-m", "--delete", "--move") for a in args_low[1:]) and not any(
                a in ("-D", "-M") for a in args[1:]
            )
        if sub == "remote":
            return len(args_low) == 1 or args_low[1:] == ["-v"]
        return False
    return False


def is_read_only_command(command: str) -> bool:
    """Return True if command is a strictly read-only inspection or navigation command."""
    segments = _split_unquoted_pipes(command)
    if not segments:
        return False
    return all(_is_segment_read_only(seg) for seg in segments)


def requires_confirmation(level: str, mode: str) -> bool:
    """
    Decide if the user must confirm before running.
    """
    if mode == "noob":
        return level in ("green", "yellow", "red", "skull")  # always confirm
    elif mode == "learner":
        return level in ("yellow", "red", "skull")
    else:  # pro
        return level in ("red", "skull")


def requires_pattern_confirmation(level: str, mode: str, command: str) -> bool:
    """Skip confirmation in noob mode for strictly read-only green commands."""
    if level == "green" and mode == "noob" and is_read_only_command(command):
        return False
    return requires_confirmation(level, mode)


def requires_explicit_yes(level: str) -> bool:
    """Skull-level ops require typing 'yes' explicitly."""
    return level == "skull"
