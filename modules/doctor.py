# =============================================================================
# modules/doctor.py — Full Health Checker
# Version: 0.9.2 | Phase 8 — Pure Data Engine
# =============================================================================

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

from modules.device import detect_environment, get_ram
from modules.packages import adapt_pkg_command, is_installed as pkg_is_installed

CONFIG_DIR   = os.path.expanduser("~/.vernux")
INSTALL_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR     = os.path.join(INSTALL_DIR, "data")

AGGRESSIVE_BRANDS = {"xiaomi", "redmi", "oppo", "realme", "vivo", "iqoo"}


def _run(argv: list[str]) -> tuple[str, int]:
    """Run a command without shell interpolation."""
    try:
        r = subprocess.run(argv, shell=False, capture_output=True, text=True, timeout=6)
        return r.stdout.strip(), r.returncode
    except Exception:
        return "", 1


def _chk(name: str, status: str, msg: str, fix: str = "") -> dict:
    return {"name": name, "status": status, "message": msg, "fix": fix}


# ── Python & runtime ──────────────────────────────────────────────────────────

def check_python_version() -> dict:
    v = sys.version_info
    s = f"{v.major}.{v.minor}.{v.micro}"
    if v >= (3, 8):
        return _chk("Python version", "ok", s)
    return _chk("Python version", "fail", f"{s} — need 3.8+", adapt_pkg_command("pkg install python3 -y"))


def check_python_deps() -> dict:
    """Check all stdlib modules VERNUX uses."""
    required = ["json", "os", "re", "subprocess", "shutil",
                "hashlib", "threading", "difflib"]
    missing  = []
    for mod in required:
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        return _chk("Python stdlib", "fail", f"Missing: {', '.join(missing)}")
    return _chk("Python stdlib", "ok", "All modules available")


# ── Storage ───────────────────────────────────────────────────────────────────

def check_storage_permission() -> dict:
    env = detect_environment()
    if env != "termux":
        home = os.path.expanduser("~")
        if os.access(home, os.W_OK):
            return _chk("Storage permission", "ok", f"{env} home folder writable")
        return _chk("Storage permission", "warn", f"{home} not writable")

    for sdcard in ("/sdcard", os.path.expanduser("~/storage/shared")):
        if os.path.exists(sdcard) and os.access(sdcard, os.R_OK):
            if os.access(sdcard, os.W_OK):
                return _chk("Storage permission", "ok", f"{sdcard} readable + writable")
            return _chk("Storage permission", "warn", f"{sdcard} readable but not writable",
                        "Run: termux-setup-storage")
    return _chk("Storage permission", "warn", "/sdcard not accessible",
                "Run: termux-setup-storage  (then Allow the popup)")


def check_storage_space() -> dict:
    try:
        usage   = shutil.disk_usage(os.path.expanduser("~"))
        free_gb = usage.free / 1e9
        used_pct = int(usage.used / usage.total * 100)
        clean_fix = adapt_pkg_command("pkg autoclean")
        if free_gb < 0.2:
            return _chk("Storage space", "fail",
                        f"{free_gb:.2f}GB free ({used_pct}% used) — critically low",
                        f"Free space: {clean_fix} && rm unneeded files")
        if free_gb < 1.0:
            return _chk("Storage space", "warn",
                        f"{free_gb:.1f}GB free ({used_pct}% used)",
                        f"Consider: {clean_fix} to free cached packages")
        return _chk("Storage space", "ok", f"{free_gb:.1f}GB free ({used_pct}% used)")
    except Exception:
        return _chk("Storage space", "warn", "Could not check")


def check_sdcard_storage() -> dict:
    env = detect_environment()
    if env != "termux":
        return _chk("SD card / internal", "ok", f"Not Android ({env}) — using home storage")

    for sdcard in ("/sdcard", os.path.expanduser("~/storage/shared")):
        if os.path.exists(sdcard):
            try:
                usage = shutil.disk_usage(sdcard)
                free_gb = usage.free / 1e9
                if free_gb < 0.5:
                    return _chk("SD card / internal", "warn", f"{free_gb:.1f}GB free — low")
                return _chk("SD card / internal", "ok", f"{free_gb:.1f}GB free ({sdcard})")
            except Exception:
                return _chk("SD card / internal", "warn", "Could not read SD card usage")
    return _chk("SD card / internal", "warn", "Not mounted", "Run: termux-setup-storage")


# ── RAM ───────────────────────────────────────────────────────────────────────

def check_ram() -> dict:
    ram = get_ram()
    total_gb = ram.get("total_gb", 0.0)
    avail_gb = ram.get("available_gb", 0.0)
    total_mb = ram.get("total_mb", 0)
    avail_mb = ram.get("available_mb", 0)
    if total_mb <= 0:
        return _chk("RAM available", "warn", "Could not read system RAM")
    used_pct = int((total_mb - avail_mb) / total_mb * 100) if total_mb else 0
    if avail_gb < 0.2:
        return _chk("RAM available", "warn",
                    f"{avail_gb:.2f}GB free of {total_gb:.1f}GB ({used_pct}% used) — low")
    return _chk("RAM available", "ok",
                f"{avail_gb:.2f}GB free of {total_gb:.1f}GB ({used_pct}% used)")


# ── Network ───────────────────────────────────────────────────────────────────

def check_internet() -> dict:
    out, code = _run(["ping", "-c", "1", "-W", "3", "8.8.8.8"])
    if code == 0:
        m = re.search(r"time=([\d.]+)", out)
        rtt = f" ({m.group(1)}ms)" if m else ""
        return _chk("Internet", "ok", f"Connected{rtt}")
    _, code3 = _run(["curl", "-s", "--max-time", "5", "https://github.com"])
    if code3 == 0:
        return _chk("Internet", "ok", "Connected (GitHub reachable)")
    return _chk("Internet", "warn", "No response — check WiFi or mobile data")


# ── Packages ──────────────────────────────────────────────────────────────────

def check_package(pkg: str, display: str = None) -> dict:
    name = display or pkg
    if shutil.which(pkg):
        version_out, _ = _run([pkg, "--version"])
        ver = version_out.splitlines()[0][:40] if version_out else "installed"
        return _chk(name, "ok", ver)
    if pkg_is_installed(pkg):
        return _chk(name, "ok", "installed")
    return _chk(name, "warn", "Not installed", adapt_pkg_command(f"pkg install {pkg} -y"))


def check_termux_api() -> dict:
    if detect_environment() != "termux":
        return _chk("termux-api", "ok", "Optional (Android/Termux only)")
    if shutil.which("termux-battery-status"):
        return _chk("termux-api", "ok", "Installed")
    return _chk("termux-api", "warn", "Not installed",
                "pkg install termux-api  (+ install Termux:API app from F-Droid)")


# ── Git config ────────────────────────────────────────────────────────────────

def check_git_config() -> dict:
    name,  _ = _run(["git", "config", "--global", "user.name"])
    email, _ = _run(["git", "config", "--global", "user.email"])
    branch, _ = _run(["git", "config", "--global", "init.defaultBranch"])
    missing = []
    if not name:  missing.append("user.name")
    if not email: missing.append("user.email")
    if not missing:
        br_note = "" if branch == "main" else f" (defaultBranch={branch or 'master'})"
        return _chk("git config", "ok", f"{name} <{email}>{br_note}")
    fix = " && ".join([
        f'git config --global user.name "Your Name"' if "user.name" in missing else "",
        f'git config --global user.email "you@email.com"' if "user.email" in missing else "",
    ]).strip(" && ")
    return _chk("git config", "warn", f"Missing: {', '.join(missing)}", fix)


# ── VERNUX data ───────────────────────────────────────────────────────────────

def check_vernux_data() -> dict:
    checks = {
        "patterns.json": ("patterns", 100),
        "pkg_cache.json": ("packages", 30),
        "recipes.json":   ("recipes",  5),
    }
    issues = []
    for fname, (key, min_count) in checks.items():
        fpath = os.path.join(DATA_DIR, fname)
        if not os.path.exists(fpath):
            issues.append(f"{fname} missing")
            continue
        try:
            with open(fpath) as f:
                d = json.load(f)
            count = len(d.get(key, []))
            if count < min_count:
                issues.append(f"{fname}: {count} {key} (expected ≥{min_count})")
        except Exception:
            issues.append(f"{fname}: corrupted")

    if issues:
        return _chk("VERNUX data files", "fail",
                    "; ".join(issues), "Run: python3 tools/build_db.py")

    lib_path = os.path.join(DATA_DIR, "library.json")
    lib_note = "library not built (optional — run vernux update)"
    if os.path.exists(lib_path):
        try:
            with open(lib_path) as f:
                lib_count = len(json.load(f).get("commands", {}))
            lib_note = f"library: {lib_count} cmds"
        except Exception:
            lib_note = "library corrupted"
    return _chk("VERNUX data files", "ok", f"patterns + packages + recipes + {lib_note}")


def check_device_profile() -> dict:
    path = os.path.join(CONFIG_DIR, "device.json")
    if not os.path.exists(path):
        return _chk("Device profile", "warn", "Not built yet",
                    "Run vernux once to build it")
    try:
        with open(path) as f:
            d = json.load(f)
        tier  = d.get("tier", "?")
        brand = d.get("brand", "?")
        ram   = d.get("ram", {}).get("total_gb", 0)
        return _chk("Device profile", "ok",
                    f"{brand.capitalize()}, {ram:.1f}GB RAM, {tier} tier")
    except Exception:
        return _chk("Device profile", "warn", "Corrupted — will rebuild on next run")


def check_vernux_config() -> dict:
    path = os.path.join(CONFIG_DIR, "config.json")
    if not os.path.exists(path):
        return _chk("VERNUX config", "warn", "Not created yet — run vernux first")
    try:
        with open(path) as f:
            d = json.load(f)
        mode = d.get("mode", "noob")
        lang = d.get("lang", "en")
        return _chk("VERNUX config", "ok", f"mode={mode}, lang={lang}")
    except Exception:
        return _chk("VERNUX config", "warn", "Corrupted",
                    f"Delete {path} and run vernux to recreate")


# ── Android / Brand quirks ────────────────────────────────────────────────────

def check_brand_quirks() -> dict:
    if detect_environment() != "termux":
        return _chk("Brand quirks", "ok", "Desktop/Linux environment — no Android OEM restrictions")
    brand_out, _ = _run(["getprop", "ro.product.brand"])
    brand = brand_out.lower().strip()
    if not brand or brand == "unknown":
        return _chk("Brand quirks", "ok", "Brand not detected or no known issues")

    QUIRK_MAP = {
        "xiaomi": "MIUI may kill background processes. Disable battery optimization for Termux.",
        "redmi":  "MIUI may kill background processes. Disable battery optimization for Termux.",
        "oppo":   "ColorOS may restrict storage. Settings → Apps → Termux → Permissions → Files.",
        "realme": "Realme UI may restrict background. Disable battery optimization.",
        "vivo":   "VivoUI may kill background. i Manager → Battery → Termux → Allow.",
        "iqoo":   "VivoUI may kill background. Check battery optimization settings.",
    }
    if brand in QUIRK_MAP:
        return _chk("Brand quirks", "warn",
                    f"{brand.capitalize()}: {QUIRK_MAP[brand]}")
    return _chk("Brand quirks", "ok", f"Brand: {brand.capitalize()} — no known issues")


def check_battery_optimization() -> dict:
    """Heuristic: check if termux-wake-lock works (needs termux-api on Android)."""
    if detect_environment() != "termux":
        return _chk("Wake lock available", "ok", "Not required outside Android")
    if not shutil.which("termux-battery-status"):
        return _chk("Wake lock available", "warn",
                    "termux-api not installed — can't check",
                    "pkg install termux-api")
    return _chk("Wake lock available", "ok",
                "termux-wake-lock available (prevents background kill)")


# ── Git repo health ───────────────────────────────────────────────────────────

def check_git_repo() -> dict:
    out, code = _run(["git", "-C", INSTALL_DIR, "status", "--short"])
    if code != 0:
        return _chk("VERNUX git repo", "warn",
                    "Not a git repo (can't auto-update)",
                    "Re-install with install.sh for auto-updates")
    branch_out, _ = _run(["git", "-C", INSTALL_DIR, "branch", "--show-current"])
    branch = branch_out.strip() or "main"
    state = "Clean" if not out else f"{len(out.splitlines())} local change(s)"
    return _chk("VERNUX git repo", "ok", f"{state}, branch: {branch}")


# ── VERNUX version ────────────────────────────────────────────────────────────

def check_vernux_version() -> dict:
    try:
        from modules import VERSION, PHASE_NAME
        return _chk("VERNUX version", "ok", f"v{VERSION} ({PHASE_NAME})")
    except Exception:
        return _chk("VERNUX version", "warn", "Could not read version")


# ── run_all_checks ────────────────────────────────────────────────────────────

def run_all_checks() -> list[dict]:
    """Run all 20 health checks. Returns list of check result dicts."""
    return [
        # Runtime
        check_vernux_version(),
        check_python_version(),
        check_python_deps(),
        # Storage
        check_storage_space(),
        check_sdcard_storage(),
        check_storage_permission(),
        # RAM
        check_ram(),
        # Network
        check_internet(),
        # Core packages
        check_package("git",  "git"),
        check_package("curl", "curl"),
        check_package("wget", "wget"),
        check_package("zip",  "zip"),
        check_git_config(),
        check_termux_api(),
        # VERNUX data
        check_vernux_data(),
        check_device_profile(),
        check_vernux_config(),
        check_git_repo(),
        # Android
        check_brand_quirks(),
        check_battery_optimization(),
    ]


def run_quick_checks() -> list[dict]:
    """Faster subset — skip network and brand checks."""
    return [
        check_vernux_version(),
        check_python_version(),
        check_storage_space(),
        check_ram(),
        check_vernux_data(),
        check_vernux_config(),
    ]
