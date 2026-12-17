# =============================================================================
# modules/updater.py — Self-Update & Offline Knowledge Refresh
# Version: 0.9.2 | Phase 8 — Pure Data Engine
# =============================================================================

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

VERNUX_DIR  = os.path.expanduser("~/.vernux")
INSTALL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GITHUB_API  = "https://api.github.com/repos/DeVenLucaz/Vernux/releases/latest"
RAW_BASE    = "https://raw.githubusercontent.com/DeVenLucaz/Vernux"
DEFAULT_REF = "main"


def _run(argv: list[str], capture: bool = True, timeout: int = 30) -> tuple[str, int]:
    """Run a subprocess without a shell."""
    try:
        r = subprocess.run(
            argv, shell=False, capture_output=capture,
            text=True, timeout=timeout,
        )
        return r.stdout.strip(), r.returncode
    except subprocess.TimeoutExpired:
        return "", -1
    except Exception as e:
        return str(e), -1


def _fetch_raw(url: str, timeout: int = 20) -> str | None:
    """Fetch raw UTF-8 content from a URL using stdlib urllib."""
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": f"Vernux/{get_current_version()}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) >= 400:
                return None
            data = resp.read().decode("utf-8", errors="replace")
            return data if data.strip() else None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def _fetch_json(url: str) -> dict | None:
    """Fetch and parse JSON from a URL."""
    raw = _fetch_raw(url, timeout=15)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _atomic_write_json(path: str, data: dict):
    """Write JSON via a sibling temp file so partial failures never corrupt data."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def _resolve_raw_base(release_tag: str = "") -> str:
    """Pin raw data fetches to the latest published release tag when available."""
    ref = release_tag.strip() or DEFAULT_REF
    return f"{RAW_BASE}/{ref}"


def get_current_version() -> str:
    try:
        from modules import VERSION
        return VERSION
    except Exception:
        return "0.0.0"


def compare_versions(current: str, latest: str) -> bool:
    """Returns True if latest > current."""
    def parse(v: str) -> tuple:
        v = v.lstrip("v")
        parts = v.split(".")
        try:
            return tuple(int(p) for p in parts)
        except ValueError:
            return (0, 0, 0)
    return parse(latest) > parse(current)


def check_for_update() -> dict:
    """
    Check GitHub releases API for a newer version.
    Returns {available: bool, latest_version: str, current_version: str, tag_name: str, url: str}
    """
    current = get_current_version()
    data    = _fetch_json(GITHUB_API)

    if not data:
        return {
            "available":       False,
            "latest_version":  current,
            "current_version": current,
            "tag_name":        "",
            "url":             "",
            "error":           "Could not reach GitHub — check your internet.",
        }

    tag_name = data.get("tag_name", "")
    latest   = tag_name.lstrip("v")
    url      = data.get("html_url", "")

    return {
        "available":       compare_versions(current, latest),
        "latest_version":  latest,
        "current_version": current,
        "tag_name":        tag_name,
        "url":             url,
        "error":           "",
    }


def do_code_update() -> dict:
    """
    Pull latest code from GitHub via git pull.
    Returns {ok: bool, message: str}
    """
    if not shutil.which("git"):
        return {"ok": False, "message": "git not found. Run: pkg install git"}

    _, git_code = _run(["git", "-C", INSTALL_DIR, "rev-parse", "--git-dir"])
    if git_code != 0:
        return {"ok": False, "message": "VERNUX directory is not a git repo. Re-install with install.sh"}

    out, code = _run(["git", "-C", INSTALL_DIR, "pull", "--ff-only"])
    if code == 0:
        if "Already up to date" in out:
            return {"ok": True, "message": "Already up to date."}
        return {"ok": True, "message": f"Updated successfully.\n{out[:200]}"}
    return {"ok": False, "message": f"git pull failed: {out[:200]}"}


def _refresh_data_file(rel_path: str, top_key: str, label: str,
                       reload_cb=None, raw_base: str | None = None) -> dict:
    """Fetch, validate, atomically write, and clear cache for one JSON dataset."""
    base = raw_base or _resolve_raw_base()
    url  = f"{base}/{rel_path}"
    raw  = _fetch_raw(url, timeout=30)
    if not raw:
        return {"ok": False, "count": 0, "message": f"Could not fetch {label}."}
    try:
        data  = json.loads(raw)
        items = data.get(top_key, []) if isinstance(data, dict) else []
        if not isinstance(items, list) or len(items) == 0:
            return {"ok": False, "count": 0, "message": f"Empty {label} received."}
        target = os.path.join(INSTALL_DIR, rel_path)
        if os.path.exists(target):
            try:
                with open(target) as f:
                    existing_data = json.load(f)
                existing_items = existing_data.get(top_key, []) if isinstance(existing_data, dict) else []
                if (
                    rel_path == "data/patterns.json"
                    and isinstance(existing_items, list)
                    and len(items) < len(existing_items)
                ):
                    return {
                        "ok": False,
                        "count": len(existing_items),
                        "message": "Skipped: remote release has fewer patterns than local.",
                    }
                if existing_data == data:
                    return {"ok": True, "count": len(items), "message": f"{label.capitalize()} already up to date."}
            except Exception:
                pass
        _atomic_write_json(target, data)
        if reload_cb:
            try:
                reload_cb()
            except Exception:
                pass
        return {"ok": True, "count": len(items), "message": f"{label.capitalize()} updated: {len(items)}."}
    except Exception as e:
        return {"ok": False, "count": 0, "message": f"Failed to parse {label}: {e}"}


def refresh_pkg_cache(raw_base: str | None = None) -> dict:
    """Fetch latest pkg_cache.json from GitHub."""
    def _clear():
        import modules.packages as pkg_module
        pkg_module._PKG_CACHE = None
    return _refresh_data_file("data/pkg_cache.json", "packages", "package cache", _clear, raw_base)


def refresh_patterns(raw_base: str | None = None) -> dict:
    """Fetch latest patterns.json from GitHub."""
    def _clear():
        import modules.matcher as matcher
        matcher._PATTERNS_CACHE = None
    return _refresh_data_file("data/patterns.json", "patterns", "patterns", _clear, raw_base)


def refresh_recipes(raw_base: str | None = None) -> dict:
    """Fetch latest recipes.json from GitHub."""
    def _clear():
        import modules.recipes as rec
        rec._RECIPES_CACHE = None
    return _refresh_data_file("data/recipes.json", "recipes", "recipes", _clear, raw_base)


def refresh_library(verbose: bool = True) -> dict:
    """
    Rebuild the offline command library from tldr-pages.
    Runs tools/build_library_tldr.py --quiet.
    Returns {"ok": bool, "message": str}.
    """
    tool = os.path.join(INSTALL_DIR, "tools", "build_library_tldr.py")
    if not os.path.exists(tool):
        return {"ok": False, "message": "build_library_tldr.py not found"}
    try:
        result = subprocess.run(
            [sys.executable, tool, "--quiet"],
            cwd=INSTALL_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=120,
        )
        if result.returncode == 0:
            return {"ok": True, "message": "Library refreshed"}
        err = (result.stderr or result.stdout or "unknown error").strip()[:120]
        return {"ok": False, "message": err}
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "Library refresh timed out"}
    except Exception as e:
        return {"ok": False, "message": str(e)[:120]}


def run_full_update(verbose: bool = True) -> dict:
    """
    Full update pipeline:
      1. Check for new release version
      2. Pull code if newer release is available
      3. Refresh pkg_cache, patterns, recipes, library cleanly
    Returns summary dict.
    """
    results = {
        "code_update":   None,
        "pkg_cache":     None,
        "patterns":      None,
        "recipes":       None,
        "library":       None,
        "version_check": None,
    }

    ver_info = check_for_update()
    results["version_check"] = ver_info
    raw_base = _resolve_raw_base(ver_info.get("tag_name", "") if ver_info.get("available") else "")

    if ver_info.get("available"):
        results["code_update"] = do_code_update()
    else:
        results["code_update"] = {
            "ok": True,
            "message": f"Code up to date (v{ver_info['current_version']})",
        }

    results["pkg_cache"] = refresh_pkg_cache(raw_base=raw_base)
    results["patterns"]  = refresh_patterns(raw_base=raw_base)
    results["recipes"]   = refresh_recipes(raw_base=raw_base)
    results["library"]   = refresh_library(verbose=verbose)

    return results
