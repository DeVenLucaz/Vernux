# =============================================================================
# tools/build_patterns_db.py — Pattern Database Builder
# Version: 0.1.0
# =============================================================================
# Fetches data from two open-source sources and converts them into
# Vernux's patterns.json format, merging with existing handwritten patterns.
#
# Sources:
#   1. NL2Bash (MIT)  — ~9,000 English↔command pairs from StackOverflow
#      https://github.com/TellinaTool/nl2bash
#   2. tldr-pages (CC0) — community cheatsheets, one .md per command
#      https://github.com/tldr-pages/tldr/releases/latest/download/tldr.zip
#
# Output:
#   data/patterns_generated.json  — new patterns from external sources
#   data/patterns.json            — merged: handwritten + generated (no duplicates)
#
# Usage:
#   python tools/build_patterns_db.py              # full build
#   python tools/build_patterns_db.py --nl2bash    # NL2Bash only
#   python tools/build_patterns_db.py --tldr       # tldr-pages only
#   python tools/build_patterns_db.py --dry-run    # show stats, don't write
#   python tools/build_patterns_db.py --limit 200  # cap new patterns at N
#
# Important: generated patterns have source_credit="nl2bash" or "tldr"
# They use description_learner only — noob descriptions need human review.
# Run with --review after to audit generated patterns before shipping.
# =============================================================================

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT         = Path(__file__).parent.parent
DATA_DIR     = ROOT / "data"
PATTERNS_IN  = DATA_DIR / "patterns.json"
PATTERNS_GEN = DATA_DIR / "patterns_generated.json"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.matcher import STOP_WORDS, SYNONYMS
from modules.safety import classify as safety_classify
from tools.build_db import validate_entry
from tools.review_patterns import _clean_plain_text, auto_noob_desc

# ---------------------------------------------------------------------------
# Termux-relevant command filter
# ---------------------------------------------------------------------------

TERMUX_COMMANDS = {
    # Core navigation & files
    "ls", "cd", "pwd", "mkdir", "rmdir", "rm", "cp", "mv", "cat", "less", "more",
    "head", "tail", "touch", "find", "file", "stat", "tree", "ln", "readlink",
    "realpath", "basename", "dirname", "chmod", "du", "df", "wc", "sort", "uniq",
    "cut", "tr", "tee", "xargs",
    # Archives
    "zip", "zipinfo", "unzip", "tar", "gzip", "gunzip", "bzip2", "xz", "7z",
    # Text processing
    "grep", "sed", "awk", "diff", "patch", "strings", "hexdump", "xxd", "base64",
    "md5sum", "sha256sum", "sha1sum", "od", "split", "csplit", "col", "column",
    "fold", "fmt", "nl", "rev", "paste", "join", "expand", "unexpand",
    # Network
    "curl", "wget", "http", "ssh", "scp", "sftp", "rsync", "ping", "nc", "netcat",
    "nmap", "netstat", "ifconfig", "ip", "ss", "dig", "nslookup", "host",
    "traceroute", "whois", "ssh-keygen", "ssh-copy-id", "openssl", "gpg", "aria2c",
    # Packages
    "pkg", "pip", "pip3", "npm", "npx", "gem", "cargo", "go",
    # Git / GitHub
    "git", "gh",
    # Processes
    "ps", "kill", "pkill", "killall", "top", "htop", "btop", "nice", "renice",
    "nohup", "tmux", "watch", "ncdu",
    # System info
    "free", "uname", "uptime", "date", "cal", "who", "whoami", "id", "hostname",
    "lscpu", "lsof", "env", "printenv", "getprop",
    # Editors
    "nano", "vim", "vi", "micro", "nvim",
    # Shell / scripting
    "echo", "printf", "history", "clear", "reset", "sleep", "bc",
    # Dev tools
    "python3", "python", "node", "nodejs", "ruby", "perl", "php", "java", "javac",
    "clang", "make", "cmake", "ninja", "rustc", "ffmpeg", "ffprobe", "convert",
    "magick", "sqlite3", "mysql", "redis-cli", "yt-dlp",
    # Modern utils
    "jq", "yq", "fzf", "rg", "ripgrep", "fd", "bat", "tldr",
    # Termux-specific
    "termux-setup-storage", "termux-wake-lock", "termux-wake-unlock",
    "termux-share", "termux-clipboard-get", "termux-clipboard-set",
    "termux-notification", "termux-open", "termux-open-url",
    "termux-battery-status", "termux-info", "termux-toast", "termux-vibrate",
    "termux-volume", "termux-brightness", "termux-torch",
    "termux-wifi-connectioninfo", "termux-telephony-deviceinfo", "termux-tts-speak",
}

SKIP_TLDR_COMMANDS = {
    "sudo", "su", "cron", "crontab", "at", "dd", "mount", "umount", "fsck",
    "docker", "kubectl", "which", "lspci", "lsblk", "strace", "eval", "exec",
    "true", "false", "yes", "read", "source", "export", "alias", "unalias",
    "exit", "wait", "test", "fg", "bg", "jobs", "chroot", "halt", "reboot",
    "shutdown", "mkfs", "fdisk", "parted", "systemctl", "service", "chown", "chgrp",
    "screen", "emacs", "fish", "zsh", "sh", "bash", "bash-it", "locate",
    "apt", "apt-get", "7za", "gcc", "g++", "info", "man", "ssh-agent",
    "am", "bugreport", "bugreportz", "cmd", "dalvikvm", "dumpsys", "input",
    "monkey", "pm", "screencap", "screenrecord", "settings", "wm", "logcat",
}

TLDR_SUBCOMMAND_PREFIXES = {"git", "gh", "termux", "ssh", "pip", "npm", "cargo", "go"}

# Commands pre-installed in Termux / POSIX environments (don't prompt pkg install)
CORE_PREINSTALLED_BINS = {
    "ls", "cd", "pwd", "mkdir", "rmdir", "rm", "cp", "mv", "cat", "less", "more",
    "head", "tail", "touch", "find", "stat", "ln", "readlink", "realpath",
    "basename", "dirname", "chmod", "du", "df", "wc", "sort", "uniq", "cut",
    "tr", "tee", "xargs", "grep", "sed", "awk", "diff", "patch", "strings",
    "base64", "md5sum", "sha256sum", "sha1sum", "od", "split", "fold", "fmt",
    "nl", "rev", "paste", "join", "expand", "unexpand", "tar", "gzip", "gunzip",
    "bzip2", "xz", "ps", "kill", "pkill", "killall", "top", "nice", "renice",
    "nohup", "watch", "free", "uname", "uptime", "date", "cal", "who", "whoami",
    "id", "hostname", "env", "printenv", "echo", "printf", "history", "clear",
    "reset", "sleep", "pkg", "ping", "ifconfig", "getprop", "termux-setup-storage",
    "termux-info",
}

TERMUX_PKG_FOR_BIN = {
    "git": "git",
    "gh": "gh",
    "pip": "python3",
    "pip3": "python3",
    "python": "python3",
    "python3": "python3",
    "node": "nodejs",
    "nodejs": "nodejs",
    "npm": "nodejs",
    "npx": "nodejs",
    "7z": "p7zip",
    "convert": "imagemagick",
    "magick": "imagemagick",
    "rg": "ripgrep",
    "ripgrep": "ripgrep",
    "dig": "dnsutils",
    "nslookup": "dnsutils",
    "host": "dnsutils",
    "nc": "ncat",
    "netcat": "ncat",
    "ssh": "openssh",
    "scp": "openssh",
    "sftp": "openssh",
    "ssh-keygen": "openssh",
    "ssh-copy-id": "openssh",
    "ip": "iproute2",
    "ss": "iproute2",
    "java": "openjdk-21",
    "javac": "openjdk-21",
    "gcc": "clang",
    "clang": "clang",
    "sqlite3": "sqlite",
    "mysql": "mariadb",
    "vim": "vim",
    "vi": "vim",
    "nvim": "neovim",
    "rustc": "rust",
    "cargo": "rust",
    "go": "golang",
    "ruby": "ruby",
    "gem": "ruby",
    "perl": "perl",
    "php": "php",
    "curl": "curl",
    "wget": "wget",
    "rsync": "rsync",
    "nmap": "nmap",
    "tmux": "tmux",
    "nano": "nano",
    "micro": "micro",
    "jq": "jq",
    "yq": "yq",
    "fzf": "fzf",
    "fd": "fd",
    "bat": "bat",
    "ffmpeg": "ffmpeg",
    "ffprobe": "ffmpeg",
    "yt-dlp": "yt-dlp",
    "aria2c": "aria2",
    "ncdu": "ncdu",
    "htop": "htop",
    "btop": "btop",
    "tree": "tree",
    "zip": "zip",
    "zipinfo": "unzip",
    "unzip": "unzip",
    "openssl": "openssl-tool",
    "gpg": "gnupg",
    "bc": "bc",
    "file": "file",
    "whois": "whois",
    "traceroute": "traceroute",
    "http": "python-httpie",
    "tldr": "tealdeer",
    "cmake": "cmake",
    "ninja": "ninja",
    "make": "make",
    "redis-cli": "redis",
    "lscpu": "util-linux",
    "lsof": "lsof",
    "netstat": "net-tools",
    "hexdump": "util-linux",
    "xxd": "xxd",
    "col": "util-linux",
    "column": "util-linux",
    "csplit": "coreutils",
}

# Commands that are dangerous, system-destructive, or irrelevant to Termux
BLOCKLIST_COMMANDS = {
    "sudo","su","systemctl","service","init","reboot","shutdown","halt",
    "fdisk","parted","mkfs","format","apt-key","dpkg-reconfigure",
    "useradd","userdel","usermod","groupadd","passwd","visudo",
    "iptables","ufw","firewalld","semanage","chroot","debootstrap",
    "docker-compose",  # too complex for patterns
}

# NL descriptions that indicate the pair is too complex/system-specific
BLOCKLIST_NL_PATTERNS = [
    r"centos|ubuntu|debian|fedora|redhat|arch linux|gentoo",  # distro-specific
    r"systemd|systemctl|service\s+\w+\s+start",
    r"root\s+user|as\s+root|with\s+sudo",
    r"cron\s+job|crontab",  # complex
    r"ssl\s+cert|openssl\s+req|certificate",  # complex
    r"compile\s+from\s+source|build\s+from\s+source",
    r"docker\s+run|docker\s+build|dockerfile",
    r"kernel\s+module|modprobe|insmod",
    r"mount\s+partition|disk\s+partition|fdisk",
    r"iptables|firewall\s+rule",
    r"add\s+user|create\s+user|user\s+account",
    r"\bldap\b|\bsamba\b|\bnfs\b|\bsmb\b",
]

# ---------------------------------------------------------------------------
# Category inference from command
# ---------------------------------------------------------------------------

CMD_TO_CATEGORY = {
    # navigation / files
    **{c: "files" for c in ["ls","cd","pwd","mkdir","rm","cp","mv","cat",
                             "less","more","head","tail","touch","find",
                             "locate","file","stat","tree","ln","readlink",
                             "du","df","chmod","chown","chgrp","dd","sync"]},
    # archives
    **{c: "archives" for c in ["zip","zipinfo","unzip","tar","gzip","gunzip","bzip2",
                                "xz","7z","7za"]},
    # text & search
    **{c: "files" for c in ["grep","sed","awk","wc","sort","uniq","cut","tr",
                             "tee","xargs","diff","patch","strings","hexdump",
                             "xxd","base64","md5sum","sha256sum","sha1sum",
                             "od","split","csplit","col","column","fold","fmt",
                             "nl","rev","paste","join","jq","yq","rg","ripgrep",
                             "fd","bat","fzf","rmdir","realpath","basename","dirname"]},
    # network
    **{c: "network" for c in ["curl","wget","http","ssh","scp","sftp","rsync","ping","nc",
                               "netcat","nmap","netstat","ifconfig","ip","ss","dig",
                               "nslookup","host","traceroute","whois","ftp",
                               "ssh-keygen","ssh-copy-id","openssl","gpg","aria2c"]},
    # packages
    **{c: "packages" for c in ["pkg","apt","apt-get","pip","pip3","npm","npx",
                                "gem","cargo","go"]},
    # git
    "git": "git",
    "gh":  "git",
    # processes
    **{c: "processes" for c in ["ps","kill","pkill","killall","top","htop","btop",
                                 "nice","renice","jobs","fg","bg","nohup",
                                 "screen","tmux","watch","cron","crontab","at"]},
    # system
    **{c: "system" for c in ["free","uname","uptime","date","cal","who",
                              "whoami","id","hostname","lscpu","lsof","lsblk",
                              "lspci","lsusb","env","printenv","strace","ncdu"]},
    # editors
    **{c: "editors" for c in ["nano","vim","vi","emacs","micro","nvim"]},
    # shell
    **{c: "shell" for c in ["bash","sh","zsh","fish","echo","printf","read",
                             "export","source","alias","unalias","history",
                             "clear","reset","sleep","wait","test","expr",
                             "bc","dc","eval","exec"]},
    # media
    **{c: "media" for c in ["ffmpeg","ffprobe","convert","magick","yt-dlp"]},
    # programming
    **{c: "programming" for c in ["python3","python","node","nodejs","ruby",
                                   "perl","php","java","javac","gcc","clang",
                                   "make","cmake","ninja","rustc",
                                   "sqlite3","mysql","redis-cli",
                                   "mongo","docker","kubectl"]},
    # termux / android
    **{c: "android" for c in ["getprop","termux-setup-storage","termux-wake-lock",
                               "termux-wake-unlock","termux-share",
                               "termux-clipboard-get","termux-clipboard-set",
                               "termux-notification","termux-open",
                               "termux-open-url","termux-battery-status",
                               "termux-info","termux-camera-photo",
                               "termux-toast","termux-vibrate","termux-volume",
                               "termux-brightness","termux-torch",
                               "termux-wifi-connectioninfo",
                               "termux-telephony-deviceinfo","termux-tts-speak"]},
    # utils
    **{c: "navigation" for c in ["which","whereis","type","whatis","apropos",
                                  "man","info","tldr"]},
}

def infer_category(command: str) -> str:
    first = command.strip().split()[0] if command.strip() else ""
    if first.startswith("termux-"):
        return "android"
    if first.startswith("git-") or first.startswith("gh-"):
        return "git"
    return CMD_TO_CATEGORY.get(first, "system")

# ---------------------------------------------------------------------------
# Safety inference — delegates to modules.safety.classify
# ---------------------------------------------------------------------------

def infer_safety(command: str) -> str:
    return safety_classify(command)["level"]

# ---------------------------------------------------------------------------
# ID generation
# ---------------------------------------------------------------------------

def make_id(command: str, source: str, idx: int) -> str:
    first = re.sub(r'[^a-z0-9]', '_', command.strip().split()[0].lower())
    return f"{source}_{first}_{idx:04d}"

# ---------------------------------------------------------------------------
# NL2Bash fetcher + converter
# ---------------------------------------------------------------------------

NL2BASH_NL_URL = "https://raw.githubusercontent.com/TellinaTool/nl2bash/master/data/bash/all.nl"
NL2BASH_CM_URL = "https://raw.githubusercontent.com/TellinaTool/nl2bash/master/data/bash/all.cm"

def _fetch_bytes(url: str) -> bytes | None:
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Vernux/0.9.2 pattern builder"},
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except Exception as e:
        print(f"  ✗ fetch failed: {url}\n    {e}")
        return None


def _fetch_text(url: str) -> str | None:
    raw = _fetch_bytes(url)
    return raw.decode("utf-8", errors="replace") if raw is not None else None

def _nl_is_blocked(nl: str) -> bool:
    nl_low = nl.lower()
    for pat in BLOCKLIST_NL_PATTERNS:
        if re.search(pat, nl_low):
            return True
    return False

def _extract_first_command(cmd_line: str) -> str:
    """Extract the first word (binary name) from a command string."""
    stripped = cmd_line.strip().lstrip("$").strip()
    parts = stripped.split()
    return parts[0] if parts else ""

def _nl_to_triggers(nl: str) -> list[str]:
    """
    Convert a NL2Bash description into 1-3 trigger phrases.
    The NL is programmer-style — we clean it up but keep it as-is mostly.
    e.g. "Find all .py files modified in the last 7 days"
         → ["find all py files modified in last 7 days",
            "find python files modified recently"]
    """
    # Lowercase, strip trailing period
    t = nl.strip().rstrip(".")
    t = re.sub(r'\s+', ' ', t).lower()
    # Remove common preamble phrases
    t = re.sub(r'^(find\s+and\s+|search\s+for\s+and\s+)', '', t)
    # Remove quoted strings (they're usually file/path placeholders)
    t = re.sub(r"'[^']{1,30}'", '', t)
    t = re.sub(r'"[^"]{1,30}"', '', t)
    # Remove path-like segments  /home/xxx /var/www etc
    t = re.sub(r'/\S+', '', t)
    # Normalize whitespace again
    t = re.sub(r'\s+', ' ', t).strip()
    if not t or len(t) < 8:
        return []
    return [t]

def fetch_nl2bash(limit: int = 0) -> list[dict]:
    """
    Fetch NL2Bash corpus and convert to Vernux pattern dicts.
    Returns list of pattern dicts (source_credit='nl2bash').
    """
    print("\n  Fetching NL2Bash corpus...")
    nl_text = _fetch_text(NL2BASH_NL_URL)
    cm_text = _fetch_text(NL2BASH_CM_URL)
    if not nl_text or not cm_text:
        print("  ✗ Could not fetch NL2Bash data.")
        return []

    nl_lines = [l.strip() for l in nl_text.splitlines()]
    cm_lines = [l.strip() for l in cm_text.splitlines()]
    total_raw = min(len(nl_lines), len(cm_lines))
    print(f"  Raw pairs: {total_raw}")

    # Group by command — same command can have many NL descriptions
    # We merge them: multiple NL → multiple triggers, one pattern
    by_command: dict[str, dict] = {}

    skipped_blocklist = 0
    skipped_complex   = 0
    skipped_irrelevant= 0

    for i in range(total_raw):
        nl  = nl_lines[i].strip()
        cmd = cm_lines[i].strip()
        if not nl or not cmd:
            continue

        first = _extract_first_command(cmd)
        if not first:
            continue

        # Filter: must be a Termux-relevant command
        if first not in TERMUX_COMMANDS:
            skipped_irrelevant += 1
            continue

        # Filter: must not be in blocklist
        if first in BLOCKLIST_COMMANDS:
            skipped_blocklist += 1
            continue

        # Filter: NL must not describe blocked scenarios
        if _nl_is_blocked(nl):
            skipped_blocklist += 1
            continue

        # Filter: skip overly complex commands (pipes > 2, subshells, etc.)
        pipe_count = cmd.count("|")
        if pipe_count > 2:
            skipped_complex += 1
            continue
        if cmd.count("$(") > 1 or cmd.count("`") > 2:
            skipped_complex += 1
            continue
        if len(cmd) > 200:
            skipped_complex += 1
            continue

        triggers = _nl_to_triggers(nl)
        if not triggers:
            continue

        if cmd not in by_command:
            by_command[cmd] = {
                "command":  cmd,
                "triggers": [],
                "nl_descs": [],  # raw NL descriptions for description_learner
                "first":    first,
            }

        # Add trigger if not already present (dedup)
        for t in triggers:
            if t not in by_command[cmd]["triggers"]:
                by_command[cmd]["triggers"].append(t)

        by_command[cmd]["nl_descs"].append(nl)

    print(f"  Skipped irrelevant: {skipped_irrelevant}")
    print(f"  Skipped blocklist:  {skipped_blocklist}")
    print(f"  Skipped complex:    {skipped_complex}")
    print(f"  Unique commands:    {len(by_command)}")

    # Convert grouped data to pattern dicts
    patterns = []
    for idx, (cmd, data) in enumerate(by_command.items()):
        if limit and len(patterns) >= limit:
            break

        # Use the first NL description as description_learner (most concise)
        desc_learner = data["nl_descs"][0] if data["nl_descs"] else ""
        # Cap triggers at 6 per pattern
        triggers = data["triggers"][:6]
        if not triggers:
            continue

        first = data["first"]
        pattern = {
            "id":                make_id(cmd, "nl2bash", idx),
            "triggers":          triggers,
            "command":           cmd,
            "description_noob":  "",   # intentionally blank — needs human review
            "description_learner": desc_learner,
            "description_pro":   cmd,
            "example":           cmd,
            "safety":            infer_safety(cmd),
            "reversible":        False,
            "undo":              "",
            "requires":          [first] if first else [],
            "category":          infer_category(cmd),
            "source_credit":     "nl2bash",
        }
        patterns.append(pattern)

    print(f"  → {len(patterns)} patterns generated from NL2Bash")
    return patterns

# ---------------------------------------------------------------------------
# tldr-pages fetcher + converter
# ---------------------------------------------------------------------------

TLDR_ZIP_URL = "https://github.com/tldr-pages/tldr/releases/latest/download/tldr.zip"

# Platforms to pull from — ordered by priority
TLDR_PLATFORMS = ["android", "linux", "common"]

_EXAMPLE_DEFAULTS = {
    "filename": "file.txt",
    "file1": "old.txt",
    "file2": "new.txt",
    "source": "source.txt",
    "destination": "dest.txt",
    "folder": "myfolder",
    "path": "myfolder",
    "archive": "archive.tar.gz",
    "output": "output.txt",
    "query": "hello",
    "pattern": "hello",
    "regex": "error.*",
    "url": "https://example.com",
    "host": "example.com",
    "port": "8080",
    "branch": "main",
    "remote": "origin",
    "commit": "HEAD",
    "tag": "v1.0.0",
    "package": "requests",
    "user": "user",
    "pid": "1234",
    "command": "ls",
    "text": "hello",
    "count": "10",
    "line_count": "10",
    "format": "json",
    "level": "5",
    "mode": "755",
    "key": "name",
    "value": "value",
    "arg1": "item1",
    "arg2": "item2",
}


def _infer_requires(cmd_name: str, cleaned_cmd: str) -> list[str]:
    """Infer Termux package requirements accurately for a command."""
    first = cleaned_cmd.strip().split()[0] if cleaned_cmd.strip() else ""
    base = cmd_name.split("-")[0]
    for candidate in (first, cmd_name, base):
        if candidate.startswith("termux-") and candidate not in ("termux-setup-storage", "termux-info"):
            return ["termux-api"]
        if candidate in CORE_PREINSTALLED_BINS:
            return []
        if candidate in TERMUX_PKG_FOR_BIN:
            return [TERMUX_PKG_FOR_BIN[candidate]]
    return []


def _map_placeholder_name(raw_ph: str, used: set[str]) -> str:
    """Map a tldr {{placeholder}} description to a clean, distinct Vernux {param}."""
    low = raw_ph.lower().strip()
    if "|" in low and not low.startswith("["):
        opts = [o.strip() for o in low.split("|") if o.strip()]
        if all(o.isdigit() for o in opts):
            base = "level"
        elif any(ext in opts for ext in ("7z", "zip", "tar", "gzip", "json", "csv", "yaml", "xml")):
            base = "format"
        else:
            base = "mode"
    elif "url" in low or "http" in low:
        base = "url"
    elif "archive" in low or low.endswith((".zip", ".tar.gz", ".7z", ".gz", ".xz", ".bz2")):
        base = "archive"
    elif "source" in low or "from" in low or "input" in low:
        base = "source"
    elif "target" in low or "dest" in low or "output" in low or "new_" in low:
        base = "destination"
    elif "dir" in low or "folder" in low:
        base = "folder"
    elif "file" in low or low.startswith("path/to/"):
        base = "filename"
    elif "regex" in low:
        base = "regex"
    elif "pattern" in low or "search" in low or "query" in low:
        base = "query"
    elif "branch" in low:
        base = "branch"
    elif "remote" in low:
        base = "remote"
    elif "commit" in low or "hash" in low or "sha" in low:
        base = "commit"
    elif "tag" in low:
        base = "tag"
    elif "package" in low or "pkg" in low or "module" in low:
        base = "package"
    elif "host" in low or "server" in low or "domain" in low or "ip" in low:
        base = "host"
    elif "port" in low:
        base = "port"
    elif "user" in low:
        base = "user"
    elif "pid" in low:
        base = "pid"
    elif "line" in low or "count" in low or "num" in low or low == "n":
        base = "count"
    elif "command" in low or "cmd" in low:
        base = "command"
    elif "key" in low:
        base = "key"
    elif "val" in low:
        base = "value"
    elif "text" in low or "string" in low or "str" in low or "message" in low or "msg" in low:
        base = "text"
    else:
        slug = re.sub(r"[^a-z0-9]+", "_", low).strip("_")
        base = slug[:18] if slug and slug[0].isalpha() else "arg"

    if base not in used:
        used.add(base)
        return base
    if base == "filename" and "file2" not in used:
        used.add("file2")
        return "file2"
    if base == "source" and "destination" not in used:
        used.add("destination")
        return "destination"
    idx = 2
    while f"{base}{idx}" in used:
        idx += 1
    name = f"{base}{idx}"
    used.add(name)
    return name


def _clean_tldr_command(raw_cmd: str, cmd_name: str = "") -> str | None:
    """Normalize a tldr example command into Vernux {placeholder} syntax, or None if unsafe/complex."""
    ex = raw_cmd.strip()
    if (
        not ex
        or not re.match(r"^[A-Za-z0-9_.\-/]+", ex)
        or ex.startswith("{{")
        or len(ex) > 140
        or any(bad in ex for bad in (";", "&&", "||", "$(", "`", "\n", "...", "sudo ", "/dev/", "/etc/", "/var/", "/usr/local/", "header1", "\\n"))
    ):
        return None
    if cmd_name != "tldr" and ex.startswith("tldr "):
        return None

    # Expand optional/choice flags: {{[-s|--long]}} -> --long, {{[a|b]}} -> b
    cleaned = re.sub(r"\{\{\[([^|\]]+)\|([^\]]+)\]\}\}", lambda m: m.group(2).strip(), ex)
    cleaned = re.sub(r"\{\{\[([^\]]+)\]\}\}", lambda m: m.group(1).split("|")[-1].strip(), cleaned)

    raw_phs = re.findall(r"\{\{(.+?)\}\}", cleaned)
    if len(raw_phs) > 3:
        return None
    if any(any(c in ph for c in ("\n", ";", "$", "#", "\\", "{", "}")) for ph in raw_phs):
        return None

    used: set[str] = set()
    def _repl(match: re.Match) -> str:
        inner = match.group(1).strip()
        if inner.startswith("-") and "|" in inner:
            return inner.split("|")[-1].strip()
        pname = _map_placeholder_name(inner, used)
        return "{" + pname + "}"

    cleaned = re.sub(r"\{\{(.+?)\}\}", _repl, cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Reject any lingering braces outside valid {placeholder} tokens
    leftover = re.sub(r"\{[a-z][a-z0-9_]*\}", "", cleaned)
    if "{" in leftover or "}" in leftover:
        return None
    return cleaned


def _synthesize_example(cmd_template: str) -> str:
    """Replace {param} placeholders with readable example values."""
    def _repl(m: re.Match) -> str:
        key = m.group(1)
        if key in _EXAMPLE_DEFAULTS:
            return _EXAMPLE_DEFAULTS[key]
        base = re.sub(r"\d+$", "", key)
        return _EXAMPLE_DEFAULTS.get(base, f"my_{key}")
    return re.sub(r"\{(\w+)\}", _repl, cmd_template)


def _parse_tldr_md(content: str, cmd_name: str) -> dict | None:
    """Parse a tldr markdown page into structured description and raw examples."""
    lines = content.splitlines()
    description = ""
    examples = []
    current_ex = None

    for line in lines:
        line = line.rstrip()
        if line.startswith("> ") and not description:
            desc = _clean_plain_text(line[2:])
            if not desc.lower().startswith("more information"):
                description = desc
        elif line.startswith("- "):
            current_ex = _clean_plain_text(line[2:].rstrip(":"))
        elif line.strip().startswith("`") and line.strip().endswith("`") and current_ex:
            raw_cmd = line.strip()[1:-1].strip()
            examples.append((current_ex, raw_cmd))
            current_ex = None

    if not description and not examples:
        return None

    return {
        "name": cmd_name,
        "description": description,
        "examples": examples,
    }


def _tldr_example_to_triggers(cmd_name: str, ex_desc: str) -> list[str]:
    """
    Generate clear, specific trigger phrases for a tldr example.
    Anchors triggers with the command name so generic phrasing never hijacks
    core handwritten beginner patterns, plus an optional specific plain-English phrase.
    """
    desc = _clean_plain_text(ex_desc).rstrip(".")
    # Drop parenthetical remarks for cleaner triggers
    no_parens = re.sub(r"\([^)]*\)", "", desc)
    no_parens = re.sub(r"[^a-zA-Z0-9\s\-_./]", " ", no_parens)
    action = re.sub(r"\s+", " ", no_parens).strip().lower()
    if not action or len(action) < 4:
        return []

    cmd_phrase = cmd_name.replace("-", " ").lower()
    triggers: list[str] = []

    # Anchored triggers (always identify the tool/subcommand cleanly)
    if action.startswith(cmd_phrase + " "):
        triggers.append(action)
    else:
        triggers.append(f"{cmd_phrase} {action}")

    # Compact variant without filler articles/words for crisp phone typing
    filler = {
        "a", "an", "the", "of", "to", "for", "from", "into", "using", "via",
        "about", "information", "specific", "preserving", "original", "contents",
        "display", "currently", "existing", "given",
    }
    compact_words = [w for w in action.split() if w not in filler]
    if compact_words:
        compact_anchored = f"{cmd_phrase} {' '.join(compact_words)}"
        if compact_anchored not in triggers and len(compact_anchored) > len(cmd_phrase) + 2:
            triggers.append(compact_anchored)

    # Specific plain-English unanchored phrase (only when rich & unambiguous)
    meaningful = [
        SYNONYMS.get(w, w) for w in action.split()
        if w not in STOP_WORDS and len(w) > 1
    ]
    if len(meaningful) >= 4 and len(action) >= 18:
        if action not in triggers:
            triggers.append(action)

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for t in triggers:
        norm = re.sub(r"\s+", " ", t.strip().lower())
        if norm and len(norm) > 3 and norm not in seen:
            seen.add(norm)
            unique.append(norm)
    return unique[:4]


def fetch_tldr(limit: int = 0, zip_path: str | None = None) -> list[dict]:
    """
    Download (or read local) tldr.zip and convert Termux-safe examples into Vernux patterns.
    Generates one pattern per clean example across android/linux/common platforms.
    """
    if zip_path:
        print(f"\n  Reading local tldr-pages zip: {zip_path}...")
        raw_bytes = Path(zip_path).read_bytes()
    else:
        print("\n  Downloading tldr-pages zip...")
        raw_bytes = _fetch_bytes(TLDR_ZIP_URL)
        if not raw_bytes:
            print("  ✗ Could not download tldr zip.")
            return []

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except Exception as e:
        print(f"  ✗ Could not open tldr zip: {e}")
        return []

    cmd_pages: dict[str, str] = {}
    for platform in reversed(TLDR_PLATFORMS):  # android > linux > common
        prefix = f"pages/{platform}/"
        for name in zf.namelist():
            if name.startswith(prefix) and name.endswith(".md"):
                cmd_name = Path(name).stem
                try:
                    cmd_pages[cmd_name] = zf.read(name).decode("utf-8", errors="replace")
                except Exception:
                    pass

    print(f"  Pages found across {TLDR_PLATFORMS}: {len(cmd_pages)}")

    relevant: dict[str, str] = {}
    for cmd_name, content in sorted(cmd_pages.items()):
        base = cmd_name.split("-")[0]
        if cmd_name in SKIP_TLDR_COMMANDS or base in SKIP_TLDR_COMMANDS:
            continue
        if cmd_name in TERMUX_COMMANDS or (base in TLDR_SUBCOMMAND_PREFIXES and base in TERMUX_COMMANDS):
            relevant[cmd_name] = content

    print(f"  Termux-relevant pages: {len(relevant)}")

    patterns: list[dict] = []
    idx = 0
    for cmd_name, content in relevant.items():
        parsed = _parse_tldr_md(content, cmd_name)
        if not parsed:
            continue

        for ex_desc, raw_cmd in parsed["examples"]:
            if limit and len(patterns) >= limit:
                break
            if "view documentation for the original command" in ex_desc.lower():
                continue

            cleaned_cmd = _clean_tldr_command(raw_cmd, cmd_name=cmd_name)
            if not cleaned_cmd:
                continue

            triggers = _tldr_example_to_triggers(cmd_name, ex_desc)
            if not triggers:
                continue

            example_cmd = _synthesize_example(cleaned_cmd)
            s_info = safety_classify(example_cmd)
            if s_info["hard_stop"] or s_info["level"] == "skull":
                continue

            category = infer_category(cleaned_cmd)
            learner_desc = ex_desc.strip().rstrip(".") + "."
            if parsed["description"] and len(learner_desc) < 60:
                learner_desc = f"{learner_desc} ({cmd_name}: {parsed['description'].rstrip('.')})"

            pattern = {
                "id":                  make_id(cmd_name, "tldr", idx),
                "triggers":            triggers,
                "command":             cleaned_cmd,
                "description_noob":    auto_noob_desc(cleaned_cmd, ex_desc, category),
                "description_learner": learner_desc,
                "description_pro":     cleaned_cmd,
                "example":             example_cmd,
                "safety":              s_info["level"],
                "reversible":          s_info["reversible"],
                "undo":                None,
                "requires":            _infer_requires(cmd_name, cleaned_cmd),
                "category":            category,
                "source_credit":       "tldr",
            }
            ok, _ = validate_entry(pattern)
            if ok:
                patterns.append(pattern)
                idx += 1

        if limit and len(patterns) >= limit:
            break

    print(f"  → {len(patterns)} patterns generated from tldr-pages")
    return patterns

# ---------------------------------------------------------------------------
# Merge logic
# ---------------------------------------------------------------------------

def _normalize_trigger(t: str) -> str:
    return re.sub(r'\s+', ' ', t.lower().strip())

def _normalize_command(c: str) -> str:
    return re.sub(r'\s+', ' ', c.strip())

def _trigger_sig(t: str) -> tuple[str, ...]:
    toks = [
        SYNONYMS.get(w, w) for w in re.findall(r"[a-z0-9_]+", t.lower())
        if w not in STOP_WORDS and len(w) > 1
    ]
    return tuple(sorted(set(toks)))


def merge_patterns(existing: list[dict], new_patterns: list[dict]) -> tuple[list[dict], dict]:
    """
    Merge new_patterns into existing, keeping existing patterns first and
    guaranteeing zero duplicate commands or colliding triggers.
    Returns (merged_list, stats).
    """
    core_first = [p for p in existing if p.get("source_credit", "vernux") == "vernux"]
    other_existing = [p for p in existing if p.get("source_credit", "vernux") != "vernux"]
    ordered_existing = core_first + other_existing

    existing_ids = {p["id"] for p in ordered_existing if p.get("id")}
    existing_commands = {_normalize_command(p["command"]) for p in ordered_existing}
    existing_triggers = set()
    core_sigs = set()
    for p in ordered_existing:
        is_core = p.get("source_credit", "vernux") == "vernux"
        for t in p.get("triggers", []):
            existing_triggers.add(_normalize_trigger(t))
            if is_core:
                sig = _trigger_sig(t)
                if sig:
                    core_sigs.add(sig)

    added       = []
    skipped_cmd = 0
    skipped_trg = 0

    for p in new_patterns:
        cmd_norm = _normalize_command(p["command"])
        if cmd_norm in existing_commands:
            skipped_cmd += 1
            continue

        # Keep only non-colliding triggers that don't share exact core keyword signature
        clean_triggers = []
        for t in p.get("triggers", []):
            nt = _normalize_trigger(t)
            if not nt or nt in existing_triggers:
                continue
            sig = _trigger_sig(nt)
            if sig and sig in core_sigs:
                continue
            clean_triggers.append(nt)

        if not clean_triggers:
            skipped_trg += 1
            continue

        entry = dict(p)
        entry["triggers"] = clean_triggers
        if entry["id"] in existing_ids:
            suffix = 2
            while f"{entry['id']}_{suffix}" in existing_ids:
                suffix += 1
            entry["id"] = f"{entry['id']}_{suffix}"

        added.append(entry)
        existing_ids.add(entry["id"])
        existing_commands.add(cmd_norm)
        for nt in clean_triggers:
            existing_triggers.add(nt)

    merged = ordered_existing + added
    stats  = {
        "existing":     len(ordered_existing),
        "new_total":    len(new_patterns),
        "added":        len(added),
        "skipped_cmd":  skipped_cmd,
        "skipped_trg":  skipped_trg,
        "final_total":  len(merged),
    }
    return merged, stats

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="Build Vernux patterns.json from open-source NL→command data"
    )
    ap.add_argument("--nl2bash",  action="store_true", help="Include NL2Bash source")
    ap.add_argument("--tldr",     action="store_true", help="tldr-pages source (default)")
    ap.add_argument("--tldr-zip", type=str, default=None, help="Path to local tldr.zip")
    ap.add_argument("--dry-run",  action="store_true", help="Show stats without writing")
    ap.add_argument("--limit",    type=int, default=0,  help="Cap new patterns per source")
    ap.add_argument("--no-merge", action="store_true",  help="Don't merge with patterns.json")
    ap.add_argument("--keep-generated", action="store_true", help="Keep previous generated patterns instead of refreshing them")
    args = ap.parse_args()

    do_tldr    = args.tldr or not args.nl2bash
    do_nl2bash = args.nl2bash

    print("\n" + "="*60)
    print("  Vernux Pattern Database Builder")
    print("="*60)

    # Load existing patterns and preserve header metadata
    existing = []
    existing_meta = {
        "_comment": "VERNUX Pattern Library — built by tools/build_db.py + tools/build_patterns_db.py",
        "_version": "0.9.2",
        "_note": "Curated core patterns + Termux-filtered tldr-pages task patterns",
    }
    if PATTERNS_IN.exists() and not args.no_merge:
        with open(PATTERNS_IN) as f:
            d = json.load(f)
        raw_existing = d.get("patterns", [])
        if args.keep_generated:
            existing = raw_existing
        else:
            existing = [p for p in raw_existing if p.get("source_credit", "vernux") == "vernux"]
        for k in ("_comment", "_version", "_note"):
            if k in d:
                existing_meta[k] = d[k]
        print(f"\n  Existing core patterns: {len(existing)}")

    generated = []
    if do_tldr:
        tldr_pats = fetch_tldr(limit=args.limit, zip_path=args.tldr_zip)
        generated.extend(tldr_pats)

    if do_nl2bash:
        nl2bash_pats = fetch_nl2bash(limit=args.limit)
        generated.extend(nl2bash_pats)

    print(f"\n  Total generated: {len(generated)}")

    if not generated:
        print("  Nothing to add. Exiting.")
        return

    if not args.dry_run:
        DATA_DIR.mkdir(exist_ok=True)
        with open(PATTERNS_GEN, "w") as f:
            json.dump({"patterns": generated}, f, indent=2, ensure_ascii=False)
        print(f"\n  ✓ Saved generated → {PATTERNS_GEN}")
        print(f"    ({PATTERNS_GEN.stat().st_size // 1024}KB, {len(generated)} patterns)")

    if not args.no_merge and existing:
        merged, stats = merge_patterns(existing, generated)
        print(f"\n  Merge stats:")
        print(f"    Existing:         {stats['existing']}")
        print(f"    Generated:        {stats['new_total']}")
        print(f"    Added (new):      {stats['added']}")
        print(f"    Skipped (dup cmd):{stats['skipped_cmd']}")
        print(f"    Skipped (dup trg):{stats['skipped_trg']}")
        print(f"    Final total:      {stats['final_total']}")

        if not args.dry_run:
            output = {
                "_comment": existing_meta["_comment"],
                "_version": existing_meta["_version"],
                "patterns": merged,
                "_note": existing_meta["_note"],
            }
            with open(PATTERNS_IN, "w") as f:
                json.dump(output, f, indent=2, ensure_ascii=False)
            print(f"\n  ✓ Merged → {PATTERNS_IN}")
            print(f"    ({PATTERNS_IN.stat().st_size // 1024}KB, {len(merged)} patterns)")
    elif args.dry_run:
        print("\n  [dry-run] No files written.")

    print()


if __name__ == "__main__":
    main()
