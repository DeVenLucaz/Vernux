# =============================================================================
# modules/mode.py — Mode Logic & Output Filtering
# Version: 0.2.0 | Phase 1 — Core Engine
# =============================================================================

from __future__ import annotations

from modules.config import get as config_get


def get_mode() -> str:
    """Read current mode from config. Defaults to noob."""
    return config_get("mode", "noob")


def get_description(entry: dict, mode: str) -> str:
    """
    Return the right description field from a knowledge base entry
    based on the current mode.
    Falls back to description_learner then description_pro if field is empty.
    """
    key = f"description_{mode}"
    desc = entry.get(key, "").strip()
    if desc:
        return desc
    # Fallback chain
    for fallback in ("description_learner", "description_noob", "description_pro"):
        desc = entry.get(fallback, "").strip()
        if desc:
            return desc
    return entry.get("command", "")


def should_show_command(mode: str, safety_level: str) -> bool:
    """
    Determine if the raw command should be displayed to the user.
    Noob: never.
    Learner: always (educational).
    Pro: always.
    """
    if mode == "noob":
        return False
    return True


def requires_confirmation(mode: str, safety_level: str) -> bool:
    """
    Legacy wrapper kept for compatibility; delegates to modules.safety.requires_confirmation.
    """
    from modules.safety import requires_confirmation as _safety_confirm
    return _safety_confirm(safety_level, mode)


def format_pre_run(entry: dict, mode: str, params: dict = None) -> dict:
    """
    Build the full pre-run display payload for a matched entry.

    Returns:
      {
        description: str   — what VERNUX will do
        show_command: bool — whether to display the raw command
        command_parts: list — [{token, meaning}] for learner breakdown (empty for others)
      }
    """
    desc         = get_description(entry, mode)
    show_command = should_show_command(mode, entry.get("safety", "green"))

    # Substitute params into description if present
    if params:
        for key, value in params.items():
            desc = desc.replace(f"{{{key}}}", str(value))

    # Learner mode: build command breakdown
    command_parts = []
    if mode == "learner" and show_command:
        command_parts = _build_command_parts(entry.get("command", ""))

    return {
        "description":   desc,
        "show_command":  show_command,
        "command_parts": command_parts,
    }


def _build_command_parts(command: str) -> list[dict]:
    """
    Very simple command breakdown for learner mode.
    Splits on spaces and flags, returns [{token, meaning}].
    Only covers common tokens — extended in Phase 2.
    """
    KNOWN_TOKENS = {
        "pkg":       "Termux package manager",
        "install":   "install a package",
        "uninstall": "remove an installed package",
        "update":    "refresh package list from server",
        "upgrade":   "install newer versions of everything",
        "-y":        "auto-confirm (don't ask for permission)",
        "-r":        "recursive (include subfolders)",
        "-rf":       "recursive + force (no confirmation)",
        "-h":        "human-readable output",
        "-la":       "long format + all files (including hidden)",
        "-a":        "include hidden files",
        "-l":        "long format listing",
        "rm":        "permanently delete a file or folder",
        "mv":        "move or rename a file",
        "cp":        "copy a file",
        "ls":        "list files in the current directory",
        "cd":        "change to a different directory",
        "..":        "parent folder (one level up)",
        "~":         "your home folder",
        "-":         "the previous folder you were in",
        "mkdir":     "create a new folder",
        "-p":        "create parent folders if needed",
        "chmod":     "change file permissions",
        "+x":        "add execute permission (makes it runnable)",
        "git":       "git version control tool",
        "clone":     "download a repository",
        "status":    "show what has changed",
        "commit":    "save a snapshot of your changes",
        "-m":        "include a message",
        "push":      "upload changes to GitHub",
        "pull":      "download latest changes from GitHub",
        "wget":      "download a file from the internet",
        "curl":      "make an HTTP request",
        "-O":        "save output to a file",
        "python3":   "run a Python 3 script",
        "pip":       "Python package manager",
        "zip":       "create a zip archive",
        "unzip":     "extract a zip archive",
        "tar":       "create or extract .tar.gz archives",
        "-czf":      "create compressed gzip archive file",
        "-xzf":      "extract compressed gzip archive file",
        "df":        "show disk/storage usage",
        "du":        "measure file and folder sizes",
        "-sh":       "summary total in human-readable units (MB/GB)",
        "sort":      "sort lines of output",
        "-rh":       "reverse sort by human-readable size",
        "head":      "show first lines of output",
        "tail":      "show last lines of output",
        "-n":        "limit number of lines",
        "free":      "show RAM usage",
        "ping":      "test network connection",
        "-c":        "limit to N packets",
        "ps":        "show running processes",
        "aux":       "show all processes with details",
        "kill":      "stop a running process",
        "clear":     "clear the terminal screen",
        "cat":       "display file contents",
        "grep":      "search for text inside files",
        "find":      "search for files by name or type",
        "pwd":       "print current directory path",
        "ifconfig":  "show network interfaces and IP addresses",
        "command":   "shell builtin to inspect commands",
        "-v":        "show the path/type of a command",
        "nano":      "open simple terminal text editor",
        "lsof":      "list open files and connections",
        "touch":     "create an empty file or update timestamp",
        "termux-setup-storage": "grant Termux access to Android storage",
        "termux-battery-status": "read Android battery status",
        "termux-share": "open Android share sheet for a file",
        "termux-wake-lock": "keep Termux awake when screen is off",
        "termux-wake-unlock": "allow device to sleep again",
        "termux-clipboard-set": "copy text to Android clipboard",
        "termux-clipboard-get": "read text from Android clipboard",
        "termux-vibrate": "vibrate the phone briefly",
        "ssh":       "connect securely to a remote server",
        "pkill":     "stop processes matching a name",
        "diff":      "compare two files line by line",
        "date":      "show system date and time",
        "whoami":    "show current username",
        "wc":        "count lines, words, or characters",
        "base64":    "encode or decode Base64 text",
        "-d":        "decode Base64 back to original text",
        "node":      "Node.js JavaScript runtime",
        "7z":        "high-compression 7-Zip archive tool",
        "rg":        "ripgrep: fast recursive text search",
        "fd":        "fast, user-friendly file finder",
        "bat":       "cat with syntax highlighting and line numbers",
        "jq":        "filter and format JSON data",
        "rsync":     "fast incremental file/folder copy & sync",
        "nmap":      "network discovery and port scanner",
        "tmux":      "terminal multiplexer (multiple panes/sessions)",
        "sqlite3":   "command-line SQLite database client",
        "openssl":   "cryptography, hashing, and TLS toolkit",
        "stat":      "show detailed file metadata and timestamps",
        "file":      "detect a file's actual type/format",
        "tree":      "display folders and files in a tree view",
        "cut":       "extract columns or fields from lines",
        "tr":        "translate or delete characters",
        "uniq":      "filter or count repeated adjacent lines",
        "md5sum":    "compute MD5 file checksums",
        "sha256sum": "compute SHA-256 file checksums",
        "getprop":   "read Android system properties",
        "&&":        "run next command only if this one succeeded",
        "||":        "run next command only if this one failed",
        "|":         "pipe: send output of this to next command",
        ">":         "redirect output to a file (overwrites)",
        ">>":        "redirect output to a file (appends)",
    }

    tokens = command.split()
    parts  = []
    for token in tokens:
        meaning = KNOWN_TOKENS.get(token, "")
        if meaning:
            parts.append({"token": token, "meaning": meaning})

    return parts


def format_result(result: dict, mode: str) -> dict:
    """
    Post-run: determine how to display the result based on mode.
    Returns dict with display decisions for ui.py to act on.
    """
    success = result["exit_code"] == 0

    return {
        "success":          success,
        "show_raw_output":  mode in ("learner", "pro"),
        "show_raw_error":   mode in ("learner", "pro"),
        "use_translation":  mode == "noob" or not success,
    }
