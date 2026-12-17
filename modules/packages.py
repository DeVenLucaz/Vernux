# =============================================================================
# modules/packages.py — Package Intelligence
# Version: 0.9.2 | Phase 8 — Pure Data Engine
# =============================================================================

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess

from modules.device import detect_environment

PKG_CACHE_FILE = os.path.join(os.path.dirname(__file__), "../data/pkg_cache.json")

# ---------------------------------------------------------------------------
# Name resolution map — common/wrong name → real Termux package name
# ---------------------------------------------------------------------------
NAME_MAP = {
    # Python
    "python":       "python3",
    "py":           "python3",
    "py3":          "python3",
    "python2":      "python",     # Termux has python2 as 'python'

    # Node / JS
    "node":         "nodejs",
    "node.js":      "nodejs",
    "npm":          "nodejs",     # npm comes with nodejs

    # Editors
    "vi":           "vim",
    "neovim":       "neovim",
    "nvim":         "neovim",
    "emacs":        "emacs",
    "code":         None,         # VSCode not available in Termux

    # Media
    "ffmpeg4":      "ffmpeg",
    "ffmpeg5":      "ffmpeg",
    "youtube-dl":   "yt-dlp",    # youtube-dl deprecated, use yt-dlp
    "youtubedl":    "yt-dlp",
    "yt_dlp":       "yt-dlp",
    "imagemagick":  "imagemagick",
    "convert":      "imagemagick",
    "mogrify":      "imagemagick",

    # Compilers / build
    "gcc":          "clang",      # Termux uses clang, not gcc
    "g++":          "clang",
    "cc":           "clang",
    "c++":          "clang",
    "javac":        "openjdk-21",
    "java":         "openjdk-21",

    # Network
    "ncat":         "nmap",
    "nc":           "ncat",
    "netcat":       "ncat",
    "speedtest":    "speedtest-cli",

    # Database
    "mysql":        "mariadb",
    "mysqld":       "mariadb",
    "psql":         "postgresql",
    "postgres":     "postgresql",
    "mongo":        "mongodb",    # Note: may not be available
    "redis":        "redis",

    # Web servers
    "apache":       "apache2",
    "httpd":        "apache2",

    # Shell
    "zsh":          "zsh",
    "fish":         "fish",
    "bash":         "bash",       # Already installed

    # System tools
    "sudo":         "tsu",        # tsu is the Termux sudo equivalent
    "su":           "tsu",
    "htop":         "htop",
    "btop":         "btop",
    "screen":       "tmux",       # screen isn't in Termux, use tmux

    # Compression
    "7z":           "p7zip",
    "7zip":         "p7zip",
    "rar":          "unrar",
    "gzip":         "gzip",       # usually pre-installed
    "bzip2":        "bzip2",

    # Misc
    "git":          "git",
    "curl":         "curl",
    "wget":         "wget",
    "ssh":          "openssh",
    "sshd":         "openssh",
    "sftp":         "openssh",
    "rsync":        "rsync",
    "zip":          "zip",
    "unzip":        "unzip",
    "tar":          "tar",        # pre-installed
    "nano":         "nano",
    "tmux":         "tmux",
    "figlet":       "figlet",
    "cowsay":       "cowsay",
    "lolcat":       "lolcat",
    "toilet":       "toilet",
    "nmap":         "nmap",
    "termux-api":   "termux-api",
    "ping":         "inetutils",  # ping may need inetutils
}

# ---------------------------------------------------------------------------
# Lighter alternatives map
# ---------------------------------------------------------------------------
ALTERNATIVES = {
    "mariadb":    [{"name": "sqlite", "reason": "Lightweight DB, no server needed. Great for small projects."}],
    "postgresql": [{"name": "sqlite", "reason": "Simpler, file-based. No server setup required."}],
    "openjdk-21": [{"name": "openjdk-17", "reason": "Smaller footprint, still LTS."}],
    "rust":       [{"name": "clang", "reason": "C/C++ compiler, much smaller. Use Rust only if you specifically need it."}],
    "mongodb":    [{"name": "sqlite", "reason": "Much lighter. MongoDB needs ~500MB+ RAM."}],
    "apache2":    [{"name": "nginx", "reason": "Lower memory usage, simpler config for most use cases."}],
}

_PKG_CACHE = None


def _load_cache() -> dict:
    """Load pkg_cache.json into memory. Cached after first load."""
    global _PKG_CACHE
    if _PKG_CACHE is not None:
        return _PKG_CACHE

    path = os.path.abspath(PKG_CACHE_FILE)
    if not os.path.exists(path):
        _PKG_CACHE = {"packages": []}
        return _PKG_CACHE

    try:
        with open(path) as f:
            data = json.load(f)
        # Index by name for fast lookup
        _PKG_CACHE = {p["name"]: p for p in data.get("packages", [])}
    except Exception:
        _PKG_CACHE = {}

    return _PKG_CACHE


# Common cross-platform aliases valid across apt/dnf/pacman/brew/pkg
UNIVERSAL_NAME_MAP = {
    "python":     "python3",
    "py":         "python3",
    "py3":        "python3",
    "youtube-dl": "yt-dlp",
    "youtubedl":  "yt-dlp",
    "yt_dlp":     "yt-dlp",
}


def detect_pkg_manager() -> str:
    """Detect the active system package manager ('pkg', 'apt', 'dnf', 'pacman', 'apk', or 'brew')."""
    env = detect_environment()
    if env == "termux" and shutil.which("pkg"):
        return "pkg"
    for candidate, name in (
        ("apt-get", "apt"),
        ("dnf", "dnf"),
        ("pacman", "pacman"),
        ("apk", "apk"),
        ("brew", "brew"),
        ("pkg", "pkg"),
    ):
        if shutil.which(candidate):
            return name
    return "pkg" if env == "termux" else "apt"


def _sudo_prefix() -> str:
    """Use sudo on non-Termux systems when not already root and sudo exists."""
    if detect_environment() == "termux":
        return ""
    try:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            return ""
    except OSError:
        pass
    return "sudo " if shutil.which("sudo") else ""


def adapt_pkg_command(command: str, pkg_mgr: str | None = None) -> str:
    """
    Translate a Termux 'pkg ...' command to the active host package manager.
    Returns command unchanged on Termux ('pkg').
    """
    mgr = pkg_mgr or detect_pkg_manager()
    if mgr == "pkg" or not command or "pkg " not in command:
        return command

    cmd = command.strip()
    sudo = _sudo_prefix()

    def _convert_single(seg: str) -> str:
        s = seg.strip()
        if not s.startswith("pkg "):
            return s
        parts = s.split()
        if len(parts) < 2:
            return s
        sub = parts[1]
        rest = [p for p in parts[2:] if p != "-y"]
        args_str = " ".join(rest)

        if sub == "install":
            if mgr == "apt":
                return f"{sudo}apt-get install -y {args_str}".strip()
            if mgr == "dnf":
                return f"{sudo}dnf install -y {args_str}".strip()
            if mgr == "pacman":
                return f"{sudo}pacman -S --noconfirm {args_str}".strip()
            if mgr == "apk":
                return f"{sudo}apk add {args_str}".strip()
            if mgr == "brew":
                return f"brew install {args_str}".strip()
        elif sub == "update":
            if mgr == "apt":
                return f"{sudo}apt-get update"
            if mgr == "dnf":
                return f"{sudo}dnf check-update || true"
            if mgr == "pacman":
                return f"{sudo}pacman -Sy"
            if mgr == "apk":
                return f"{sudo}apk update"
            if mgr == "brew":
                return "brew update"
        elif sub == "upgrade":
            if mgr == "apt":
                return f"{sudo}apt-get upgrade -y"
            if mgr == "dnf":
                return f"{sudo}dnf upgrade -y"
            if mgr == "pacman":
                return f"{sudo}pacman -Su --noconfirm"
            if mgr == "apk":
                return f"{sudo}apk upgrade"
            if mgr == "brew":
                return "brew upgrade"
        elif sub == "autoclean":
            if mgr == "apt":
                return f"{sudo}apt-get autoremove -y && {sudo}apt-get clean"
            if mgr == "dnf":
                return f"{sudo}dnf clean all"
            if mgr == "pacman":
                return f"{sudo}pacman -Sc --noconfirm"
            if mgr == "apk":
                return f"{sudo}apk cache clean"
            if mgr == "brew":
                return "brew cleanup"
        elif sub == "search":
            if mgr == "apt":
                return f"apt-cache search {args_str}".strip()
            if mgr == "dnf":
                return f"dnf search {args_str}".strip()
            if mgr == "pacman":
                return f"pacman -Ss {args_str}".strip()
            if mgr == "apk":
                return f"apk search {args_str}".strip()
            if mgr == "brew":
                return f"brew search {args_str}".strip()
        elif sub == "show":
            if mgr == "apt":
                return f"apt-cache show {args_str}".strip()
            if mgr == "dnf":
                return f"dnf info {args_str}".strip()
            if mgr == "pacman":
                return f"pacman -Si {args_str}".strip()
            if mgr == "apk":
                return f"apk info {args_str}".strip()
            if mgr == "brew":
                return f"brew info {args_str}".strip()
        elif sub == "list-installed":
            if mgr == "apt":
                return "dpkg -l"
            if mgr == "dnf":
                return "dnf list installed"
            if mgr == "pacman":
                return "pacman -Q"
            if mgr == "apk":
                return "apk info"
            if mgr == "brew":
                return "brew list"
        return s

    # Handle chained segments cleanly (e.g. 'pkg update && pkg upgrade -y' or 'pkg install nethogs -y && nethogs')
    tokens = re_split_chain(cmd)
    out = []
    for kind, part in tokens:
        out.append(_convert_single(part) if kind == "seg" else part)
    return " ".join(out)


def re_split_chain(cmd: str) -> list[tuple[str, str]]:
    """Split a command on '&&' / ';' while keeping operators intact."""
    import re
    parts = re.split(r"\s*(&&|;)\s*", cmd)
    res = []
    for idx, tok in enumerate(parts):
        if idx % 2 == 1:
            res.append(("op", tok))
        elif tok.strip():
            res.append(("seg", tok))
    return res


def resolve_name(common_name: str, pkg_mgr: str | None = None) -> tuple[str | None, bool]:
    """
    Resolve a common/wrong package name to the real package name for the host environment.
    Returns (real_name, was_remapped).
    Returns (None, False) if the package is known to be unavailable on this platform.
    """
    mgr = pkg_mgr or detect_pkg_manager()
    key = common_name.lower().strip()
    if mgr == "pkg":
        if key in NAME_MAP:
            real = NAME_MAP[key]
            was_remapped = (real is not None and real != key)
            return real, was_remapped
    elif key in UNIVERSAL_NAME_MAP:
        real = UNIVERSAL_NAME_MAP[key]
        return real, (real != key)
    return common_name, False


def is_installed(pkg_name: str) -> bool:
    """Check if a package or binary is currently installed across supported OSes."""
    if shutil.which(pkg_name):
        return True
    mgr = detect_pkg_manager()
    quoted = shlex.quote(pkg_name)
    checks = {
        "pkg":    f"dpkg -l {quoted} 2>/dev/null | grep -q '^ii'",
        "apt":    f"dpkg -s {quoted} >/dev/null 2>&1",
        "dnf":    f"rpm -q {quoted} >/dev/null 2>&1",
        "pacman": f"pacman -Q {quoted} >/dev/null 2>&1",
        "apk":    f"apk info -e {quoted} >/dev/null 2>&1",
        "brew":   f"brew list --versions {quoted} >/dev/null 2>&1",
    }
    cmd = checks.get(mgr, checks["pkg"])
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=5)
        return result.returncode == 0
    except Exception:
        return False


def get_cache_entry(pkg_name: str) -> dict:
    """Get cached package metadata."""
    cache = _load_cache()
    return cache.get(pkg_name, {})


def get_size_estimate(pkg_name: str) -> str:
    """Return human-readable size estimate from cache."""
    entry = get_cache_entry(pkg_name)
    mb = entry.get("size_estimate_mb", 0)
    if mb == 0:
        return "unknown size"
    if mb >= 1000:
        return f"~{mb/1000:.1f} GB"
    return f"~{mb} MB"


def get_alternatives(pkg_name: str) -> list[dict]:
    """Return lighter alternatives for a package."""
    return ALTERNATIVES.get(pkg_name, [])


def get_install_advice(pkg_name: str, mode: str,
                       ram_gb: float = 4.0, pkg_mgr: str | None = None) -> dict:
    """
    Full pre-install intelligence check across Termux and standard Linux/macOS hosts.
    """
    mgr = pkg_mgr or detect_pkg_manager()
    real_name, remapped = resolve_name(pkg_name, pkg_mgr=mgr)

    if real_name is None:
        return {
            "real_name": pkg_name, "remapped": False,
            "unavailable": True, "installed": False,
            "size": "", "ram_warning": "",
            "alternatives": [], "install_cmd": "",
        }

    installed  = is_installed(real_name)
    size       = get_size_estimate(real_name)
    alts       = get_alternatives(real_name)

    # RAM warning for heavy packages on low-RAM devices
    ram_warning = ""
    HEAVY = {"mariadb": 1.0, "postgresql": 0.8, "openjdk-21": 0.5,
              "rust": 1.0, "clang": 0.5, "mongodb": 1.5}
    min_ram = HEAVY.get(real_name, 0)
    if min_ram and ram_gb < min_ram:
        ram_warning = (f"{real_name} needs ~{min_ram:.0f}GB RAM to run well. "
                       f"Your device has {ram_gb:.1f}GB available.")

    install_cmd = adapt_pkg_command(f"pkg install {real_name} -y", pkg_mgr=mgr)

    return {
        "real_name":    real_name,
        "remapped":     remapped,
        "unavailable":  False,
        "installed":    installed,
        "size":         size,
        "ram_warning":  ram_warning,
        "alternatives": alts,
        "install_cmd":  install_cmd,
    }


def format_install_advice(advice: dict, mode: str) -> str:
    """Format install advice into a user-facing message."""
    lines = []

    if advice["unavailable"]:
        return f"  ✗  '{advice['real_name']}' isn't available in Termux."

    if advice["remapped"]:
        if mode == "noob":
            lines.append(f"  ℹ  In Termux, that's called '{advice['real_name']}'.")
        elif mode == "learner":
            lines.append(f"  ℹ  Package name corrected: → '{advice['real_name']}'")
        # pro: silent remap

    if advice["installed"]:
        if mode == "noob":
            lines.append(f"  ✔  Already installed! You're good to go.")
        elif mode == "learner":
            lines.append(f"  ✔  '{advice['real_name']}' is already installed.")
        # pro: silent

    if advice["ram_warning"] and mode != "pro":
        lines.append(f"  ⚠  {advice['ram_warning']}")

    if advice["alternatives"] and mode != "pro":
        alt = advice["alternatives"][0]
        lines.append(f"  💡 Lighter alternative: {alt['name']} — {alt['reason']}")

    return "\n".join(lines)
