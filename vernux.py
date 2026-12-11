# =============================================================================
# vernux.py — VERNUX Entry Point & CLI
# Version: 0.9.1 | Phase 8 — Pure Data Engine
# =============================================================================

import sys
import os
import re
import json
import shlex
import shutil
import struct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules                import VERSION, PHASE_NAME
from modules.config         import load_config, save_config, get as config_get, set_value
from modules.device         import load_profile, build_profile, detect_environment
from modules.matcher        import match, load_patterns, extract_params
from modules.safety         import (
    classify, requires_confirmation, requires_explicit_yes,
    requires_pattern_confirmation,
)
from modules.executor       import run, run_interactive, resolve_new_cwd, fill_params
from modules.mode           import get_mode, get_description, format_pre_run, format_result, _build_command_parts
from modules.doctor         import run_all_checks, run_quick_checks
from modules.explainer      import explain, search_commands, library_available, library_size, list_categories, lookup as lib_lookup
from modules.packages       import resolve_name, get_install_advice, format_install_advice, is_installed as pkg_is_installed, adapt_pkg_command
from modules.reality_bridge import explain_scenario
from modules.context        import get_session
from modules.recipes        import match_recipe, suggest_recipes, run_recipe, load_recipes
from modules.notify         import build_pre_task_notice
from modules.updater        import run_full_update, check_for_update
from modules.theme          import (
    THEMES, render_prompt, setup_readline,
    install_shell_integration, remove_shell_integration, get_shell_status,
)
from modules                import ui


# ---------------------------------------------------------------------------
# First-run setup
# ---------------------------------------------------------------------------
def first_run_setup():
    print()
    print(f"{ui.CYAN}{ui.BOLD}╔════════════════════════════════════════╗{ui.RESET}")
    print(f"{ui.CYAN}{ui.BOLD}║         Welcome to VERNUX              ║{ui.RESET}")
    print(f"{ui.CYAN}{ui.BOLD}║   Natural Language for Termux          ║{ui.RESET}")
    print(f"{ui.CYAN}{ui.BOLD}║   v{VERSION:<35}║{ui.RESET}")
    print(f"{ui.CYAN}{ui.BOLD}╚════════════════════════════════════════╝{ui.RESET}")
    print()
    print("  First, which mode suits you?")
    print()
    print(f"  {ui.GREEN}[1] 🟢 Noob{ui.RESET}    — Never used a terminal before")
    print(f"  {ui.YELLOW}[2] 🟡 Learner{ui.RESET} — Know a little, want to learn more")
    print(f"  {ui.RED}[3] 🔴 Pro{ui.RESET}     — Know what I'm doing, want speed")
    print()
    mode_map = {"1": "noob", "2": "learner", "3": "pro"}
    mode = None
    while mode is None:
        try:
            choice = input("  Your choice (1/2/3): ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nSetup cancelled.")
            sys.exit(0)
        mode = mode_map.get(choice)
        if mode is None:
            print("  Please enter 1, 2, or 3.")
    cfg = load_config()
    cfg["mode"]      = mode
    cfg["first_run"] = False
    save_config(cfg)
    print()
    print(f"  {ui.GREEN}✔{ui.RESET}  Mode set to {ui.BOLD}{mode.upper()}{ui.RESET}")
    print()
    print("  📱 Profiling your device...")
    profile = build_profile()
    ui.print_device_card(profile)
    if not profile["storage"]["sdcard_available"]:
        print(f"  {ui.YELLOW}⚠  Storage not set up.{ui.RESET}")
        print(f"  {ui.GRAY}   Say: 'fix termux storage access' to set it up{ui.RESET}\n")
    print(f"  {ui.GREEN}✅ Setup complete.{ui.RESET} Type what you want to do.")
    print(f"  {ui.GRAY}   Type 'help' for examples. Type 'exit' to quit.{ui.RESET}\n")


# ---------------------------------------------------------------------------
# Explain handler
# ---------------------------------------------------------------------------
def handle_explain_last(session, mode: str) -> bool:
    """Explain the most recently executed command in this session."""
    history = getattr(session, "command_history", [])
    if not history:
        print(f"\n  {ui.GRAY}No command has run in this session yet.{ui.RESET}")
        print(f"  {ui.GRAY}Try typing a task like 'files' or 'space', or type 'explain <command>'.{ui.RESET}\n")
        return False

    raw_in, real_cmd, exit_code = history[-1]
    print(f"\n  {ui.BOLD}📖  LAST COMMAND EXPLAINED{ui.RESET}")
    if raw_in and raw_in != real_cmd:
        print(f"  {ui.GRAY}You typed:{ui.RESET}  {raw_in}")
    print(f"  {ui.GRAY}Real cmd :{ui.RESET}  {ui.CYAN}{real_cmd}{ui.RESET}")
    status = f"{ui.GREEN}succeeded (exit 0){ui.RESET}" if exit_code == 0 else f"{ui.YELLOW}exited with {exit_code}{ui.RESET}"
    print(f"  {ui.GRAY}Outcome  :{ui.RESET}  {status}")

    parts = _build_command_parts(real_cmd)
    if parts:
        print(f"\n  {ui.BOLD}Piece by piece:{ui.RESET}")
        for part in parts[:8]:
            print(f"    {ui.CYAN}{part['token']:<16}{ui.RESET} {part['meaning']}")

    base_cmd = real_cmd.strip().split()[0].split("/")[-1] if real_cmd.strip() else ""
    if base_cmd:
        entry = lib_lookup(base_cmd)
        if entry:
            summary = entry.get("noob" if mode == "noob" else "learner", entry.get("short", ""))
            first_line = str(summary).splitlines()[0] if summary else ""
            if first_line:
                print(f"\n  {ui.BOLD}About '{base_cmd}':{ui.RESET} {first_line}")
        print(f"  {ui.GRAY}Tip: type 'explain {base_cmd}' for examples, or 'learn mode' to see commands every time.{ui.RESET}")
    print()
    return True


def handle_explain(args_str: str, mode: str, session=None) -> bool:
    """
    Explain a command or search the offline knowledge base.
    Priority: explain last -> COMMAND_DICT -> library.json -> close-match search -> pattern task match.
    Returns True if a command explanation or search result was found.
    """
    cmd = args_str.strip()
    if not cmd:
        lib_count = library_size()
        hint = f" ({lib_count} commands in library)" if lib_count else ""
        print(f"\n  {ui.YELLOW}Usage: explain <command or phrase>{ui.RESET}{hint}")
        print(f"  {ui.GRAY}Or type 'explain last' for your last command, or 'learn mode' to learn as you go.{ui.RESET}\n")
        return False

    if cmd.lower() in ("last", "that", "previous", "prev", "last command"):
        return handle_explain_last(session or get_session(), mode)

    # Search mode — keyword search across dict + library
    search_m = re.match(r"^search\s+(.+)$", cmd, re.IGNORECASE)
    if search_m:
        query   = search_m.group(1).strip()
        results = search_commands(query)
        if results:
            print(f"\n  {ui.CYAN}Commands matching '{query}':{ui.RESET}")
            for name, desc in results[:12]:
                print(f"  {ui.BOLD}{name:<22}{ui.RESET} {ui.GRAY}{desc}{ui.RESET}")
            print()
            return True
        print(f"\n  {ui.GRAY}No commands found for '{query}'.{ui.RESET}\n")
        return False

    # Step 1: offline lookup (COMMAND_DICT + library.json)
    result = explain(cmd, mode)
    not_found = (
        "I don't have offline documentation" in result or
        "not found in offline" in result or
        "not have offline" in result
    )

    if not not_found:
        print()
        print(result)
        print()
        return True

    # Step 2: close matches on partial/misspelled input
    close = search_commands(cmd)
    if close:
        print(f"\n  {ui.GRAY}No exact match for '{cmd}'. Similar commands:{ui.RESET}")
        for name, desc in close[:5]:
            print(f"  {ui.CYAN}▸{ui.RESET}  {ui.BOLD}{name:<22}{ui.RESET} {ui.GRAY}{desc[:60]}{ui.RESET}")
        print(f"\n  {ui.GRAY}Try: explain {close[0][0]}{ui.RESET}\n")
        return True

    # Step 3: plain-English task match — show what Vernux command performs it
    pat_res = match(cmd)
    if pat_res.get("found"):
        pat = pat_res["pattern"]
        active_sess = session or get_session()
        real_cmd, _, _ = _prepare_pattern_command(cmd, pat, pat_res.get("params", {}), active_sess.get_cwd())
        if not real_cmd:
            real_cmd = pat.get("command", "")
        real_cmd = adapt_pkg_command(real_cmd)
        desc = get_description(pat, mode)
        print(f"\n  {ui.BOLD}📖  HOW VERNUX DOES '{cmd.upper()}'{ui.RESET}")
        if desc:
            print(f"  {desc}")
        print(f"  {ui.GRAY}Command:{ui.RESET}  {ui.CYAN}{real_cmd}{ui.RESET}")
        parts = _build_command_parts(real_cmd)
        if parts:
            print(f"\n  {ui.BOLD}Piece by piece:{ui.RESET}")
            for part in parts[:8]:
                print(f"    {ui.CYAN}{part['token']:<16}{ui.RESET} {part['meaning']}")
        print()
        return True

    # Final fallback — show the not-found message
    print()
    print(result)
    print()
    return False


# ---------------------------------------------------------------------------
# Package intelligence
# ---------------------------------------------------------------------------
def _apply_package_intelligence(user_input: str, command: str,
                                params: dict, mode: str) -> tuple[str, bool]:
    """
    Resolve Termux package names, check device RAM/install state, and return
    (possibly updated command, should_continue).
    """
    pkg = (params.get("package") or "").strip().rstrip(".,")
    if not pkg:
        for pat in (r"pkg\s+install\s+(\S+)", r"install\s+(\S+)",
                    r"get\s+(\S+)", r"need\s+(\S+)"):
            m = re.search(pat, user_input.lower())
            if m:
                pkg = m.group(1).rstrip(".,")
                break
    if not pkg or pkg.startswith("{"):
        return command, True

    profile = load_profile()
    ram_gb  = profile.get("ram", {}).get("available_gb", 4.0)
    advice  = get_install_advice(pkg, mode, ram_gb)

    if advice["unavailable"]:
        print(f"\n{format_install_advice(advice, mode)}\n")
        return command, False

    if advice["remapped"] and "pkg install" in command:
        command = advice["install_cmd"]

    msg = format_install_advice(advice, mode)
    if msg.strip():
        print(msg)
    elif advice["remapped"] and mode != "pro":
        print(f"  {ui.GRAY}(using '{advice['real_name']}' — correct Termux name){ui.RESET}")

    if advice["installed"] and mode != "pro":
        if not ui.confirm("Install anyway?"):
            return command, False

    return command, True


# ---------------------------------------------------------------------------
# Intent detection — question vs action
# ---------------------------------------------------------------------------

_QUESTION_PATTERNS = re.compile(
    r"^(what\s+is|what\s+are|what\s+does|what'?s|"
    r"how\s+does|how\s+do\s+i|how\s+to|"
    r"explain|tell\s+me\s+about|describe|"
    r"why\s+is|why\s+does|why\s+do|"
    r"when\s+to\s+use|what\s+can\s+i\s+do\s+with|"
    r"difference\s+between|compare|vs\b|"
    r"is\s+\w+\s+(a|an|the)|can\s+i)\b",
    re.IGNORECASE
)

def _is_question(user_input: str) -> bool:
    """Returns True if input looks like an explanation/question query."""
    return bool(_QUESTION_PATTERNS.match(user_input.strip()))


def _extract_topic(user_input: str) -> str:
    """Pull the core topic word(s) from a question for offline lookup hints."""
    cleaned = re.sub(
        r"^(what\s+is|what\s+are|what\s+does|what'?s|how\s+does|"
        r"explain|tell\s+me\s+about|describe|why\s+is|why\s+does|"
        r"how\s+do\s+i|how\s+to|when\s+to\s+use|is\s+a|can\s+i)\s+",
        "", user_input.strip(), flags=re.IGNORECASE
    ).strip()
    cleaned = re.sub(r"^(use|run)\s+", "", cleaned, flags=re.IGNORECASE).strip()
    return " ".join(cleaned.split()[:3])


# ---------------------------------------------------------------------------
# Offline question lookup
# ---------------------------------------------------------------------------
def try_question_lookup(user_input: str, mode: str, direct_only: bool = False) -> bool:
    """
    Answer natural-language questions (e.g. 'how to use grep', 'tell me about tar')
    using offline command documentation without running arbitrary commands.
    """
    if not _is_question(user_input):
        return False

    topic = _extract_topic(user_input)
    if not topic:
        return False

    candidates = [topic, topic.split()[0]]
    if not direct_only:
        candidates += _extract_command_tokens(user_input)
    for candidate in candidates:
        if lib_lookup(candidate):
            print()
            print(explain(candidate, mode))
            print()
            return True

    if direct_only:
        return False

    results = search_commands(topic)
    if results:
        print(f"\n  {ui.CYAN}📚 Offline matches for '{topic}':{ui.RESET}")
        for name, desc in results[:5]:
            print(f"  {ui.CYAN}▸{ui.RESET}  {ui.BOLD}{name:<22}{ui.RESET} {ui.GRAY}{desc[:60]}{ui.RESET}")
        print(f"\n  {ui.GRAY}Try: explain {results[0][0]}{ui.RESET}\n")
        return True

    return False

# ---------------------------------------------------------------------------
# Library auto-suggest — called from process_match on unknown input
# ---------------------------------------------------------------------------

def _extract_command_tokens(user_input: str) -> list:
    """
    Pull candidate command tokens from natural language input.
    e.g. "what does ripgrep do" → ["ripgrep"]
         "how to use curl"      → ["curl"]
         "compress files"       → ["compress", "files"]
         "find large files"     → ["find", "large", "files"]
    """
    # Strip common question words and filler
    stop = {
        "what", "does", "how", "to", "use", "do", "is", "the",
        "a", "an", "explain", "me", "i", "can", "want", "help",
        "with", "my", "about", "for", "should", "would", "like",
        "please", "could", "in", "of", "it", "this", "that",
        "tell", "show", "give", "let", "know", "make",
    }
    words = re.findall(r'[a-z0-9_\-\.]+', user_input.lower())
    return [w for w in words if w not in stop and len(w) > 1]


def library_auto_suggest(user_input: str, mode: str) -> bool:
    """
    When pattern matching fails, check built-in COMMAND_DICT and library.json for:
      1. Direct command name match (e.g. user typed "ripgrep" or "what is ripgrep")
      2. Keyword search match on the input words

    Returns True if we printed something useful (caller should return early).
    Returns False if nothing found (caller continues to next fallback).
    """
    tokens = _extract_command_tokens(user_input)
    if not tokens:
        return False

    # Step 1: try each token as a direct command name lookup (COMMAND_DICT + library)
    for token in tokens:
        entry = lib_lookup(token)
        if entry:
            short    = entry.get("short", entry.get(mode, entry.get("noob", "")))[:140]
            synopsis = entry.get("synopsis", token)
            examples = entry.get("examples", [])
            cat      = entry.get("category", "")

            print(f"\n  {ui.CYAN}📚 Found in knowledge base:{ui.RESET}  {ui.BOLD}{token}{ui.RESET}"
                  + (f"  {ui.GRAY}[{cat}]{ui.RESET}" if cat else ""))
            print(f"  {ui.GRAY}{synopsis}{ui.RESET}")
            if short:
                print(f"\n  {short}")
            if examples:
                print(f"\n  {ui.GRAY}Example:{ui.RESET}  {examples[0]}")
            print(f"\n  {ui.GRAY}Full entry: library {token}  |  Explain: explain {token}{ui.RESET}\n")
            return True

    # Step 2: keyword search on the raw input (max 3 words to keep it focused)
    query   = " ".join(tokens[:3])
    results = search_commands(query)
    if results:
        relevant = [
            (name, desc) for name, desc in results
            if any(t in name or t in desc.lower() for t in tokens)
        ]
        if relevant:
            print(f"\n  {ui.CYAN}📚 Suggestions for '{user_input}':{ui.RESET}\n")
            for name, desc in relevant[:4]:
                entry   = lib_lookup(name)
                ex      = entry.get("examples", [""])[0] if entry else ""
                print(f"  {ui.BOLD}{name:<22}{ui.RESET}  {ui.GRAY}{desc[:55]}{ui.RESET}")
                if ex:
                    print(f"  {ui.GRAY}  eg: {ex}{ui.RESET}")
            print(f"\n  {ui.GRAY}More: library search {query}{ui.RESET}\n")
            return True

    return False

_PARAM_LABELS = {
    "filename": "File name",
    "file": "File or folder name",
    "folder_name": "Folder name",
    "folder": "Folder name",
    "path": "Folder path",
    "source": "Source file or folder",
    "destination": "Destination name or path",
    "old_name": "Current name",
    "new_name": "New name",
    "package": "App / package name",
    "query": "Search term",
    "text": "Text",
    "url": "URL",
    "message": "Message",
    "branch": "Branch name",
    "output": "Output archive name",
    "script": "Script name",
    "database": "Database name",
    "command": "Command",
    "pid": "Process ID (PID)",
    "host": "Host or address",
    "port": "Port number",
    "email": "Email address",
    "name": "Name",
}


def _resolve_self_copy_param(user_input: str, pattern: dict, params: dict, cwd: str) -> dict:
    """Resolve 'this folder' / 'current folder' placeholders on cp patterns."""
    updated = dict(params)
    raw_cmd = pattern.get("command", "")
    if (
        raw_cmd.startswith("cp ")
        and updated.get("file") == "<file>"
        and re.search(r"\b(this|current)\s+(folder|directory|dir)\b", user_input, re.IGNORECASE)
    ):
        updated["file"] = os.path.normpath(cwd)
    return updated


def _prompt_missing_params(pattern: dict, params: dict) -> dict | None:
    """Prompt the user interactively for any missing <placeholder> values."""
    updated = dict(params)
    missing_keys = [k for k, v in updated.items() if re.fullmatch(r"<\w+>", str(v))]
    if not missing_keys:
        return updated

    for key in missing_keys:
        label = _PARAM_LABELS.get(key, key.replace("_", " ").capitalize())
        try:
            val = input(f"\n  {ui.CYAN}{label}:{ui.RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return None
        if not val:
            ui.print_info("Cancelled.")
            return None
        updated[key] = val
    return updated


def _resolve_device_storage_paths(command: str) -> str:
    """Adapt Termux storage/backup paths cleanly across Android builds and desktop OSes."""
    if "/sdcard" not in command and "/data/data/com.termux/files" not in command:
        return command
    env = detect_environment()
    home = os.path.expanduser("~")
    if "/data/data/com.termux/files" in command:
        prefix = os.environ.get("PREFIX", "")
        if env == "termux" and prefix and os.path.isdir(prefix):
            command = command.replace("/data/data/com.termux/files", os.path.dirname(prefix.rstrip("/")))
        elif env != "termux":
            command = command.replace("-C /data/data/com.termux/files ./home ./usr", f"-C {shlex.quote(home)} .")

    if env == "termux":
        if "/sdcard/Download" in command and not os.path.isdir("/sdcard/Download") and os.path.isdir(os.path.join(home, "storage", "downloads")):
            command = command.replace("/sdcard/Download", os.path.join(home, "storage", "downloads"))
        elif "/sdcard/DCIM" in command and not os.path.isdir("/sdcard/DCIM") and os.path.isdir(os.path.join(home, "storage", "dcim")):
            command = command.replace("/sdcard/DCIM", os.path.join(home, "storage", "dcim"))
        elif command.strip() == "cd /sdcard" and not os.path.isdir("/sdcard") and os.path.isdir(os.path.join(home, "storage", "shared")):
            command = f"cd {shlex.quote(os.path.join(home, 'storage', 'shared'))}"
    else:
        dl = os.path.join(home, "Downloads")
        pics = os.path.join(home, "Pictures")
        if "/sdcard/Download" in command and not os.path.isdir("/sdcard/Download") and os.path.isdir(dl):
            command = command.replace("/sdcard/Download", dl)
        if "/sdcard/DCIM" in command and not os.path.isdir("/sdcard/DCIM") and os.path.isdir(pics):
            command = command.replace("/sdcard/DCIM", pics)
        if command.strip() == "cd /sdcard" and not os.path.isdir("/sdcard"):
            command = f"cd {shlex.quote(home)}"
    return command


def _prepare_pattern_command(user_input: str, pattern: dict,
                             params: dict, cwd: str) -> tuple[str, dict, str | None]:
    """
    Validate extracted placeholders, resolve current-folder self-references
    (e.g. 'save llamdrop folder to phone' when already inside ~/llamdrop),
    ensure cp uses -r for folders, and shell-quote values with spaces.
    Returns (command, updated_params, error_message_or_none).
    """
    raw_cmd = pattern.get("command", "")
    updated = _resolve_self_copy_param(user_input, pattern, params, cwd)

    missing = [str(v) for v in updated.values() if re.fullmatch(r"<\w+>", str(v))]
    if missing:
        ex = pattern.get("example", "")
        hint = f" (e.g. {ex})" if ex else ""
        return "", params, f"Missing target name for this command{hint}."

    if pattern.get("id") == "change_directory" and "path" in updated:
        target = str(updated["path"])
        explicit_dir = bool(re.search(
            r"\b(cd|folder|folders|directory|directories|dir|dirs|go|navigate)\b",
            user_input, re.IGNORECASE,
        ))
        if not explicit_dir:
            expanded = os.path.expanduser(target)
            resolved_dir = expanded if os.path.isabs(expanded) else os.path.normpath(os.path.join(cwd, expanded))
            if not os.path.isdir(resolved_dir):
                alias_bin = _APP_LAUNCH_ALIASES.get(target.lower())
                if alias_bin:
                    return "", params, f"Cannot open '{target}': '{alias_bin}' was not found on PATH."
                if os.path.isfile(resolved_dir):
                    return "", params, f"'{target}' is a file, not a folder. Try: open file {target}."
                return "", params, f"No folder or command named '{target}' was found."

    if raw_cmd.startswith("cp "):
        src_key = "file" if "file" in updated else ("source" if "source" in updated else None)
        if src_key:
            src_val = str(updated[src_key])
            expanded = os.path.expanduser(src_val)
            resolved = expanded if os.path.isabs(expanded) else os.path.join(cwd, expanded)
            if (
                not os.path.exists(resolved)
                and "/" not in src_val
                and os.path.basename(os.path.normpath(cwd)).lower() == src_val.lower()
            ):
                resolved = os.path.normpath(cwd)
                updated[src_key] = resolved

            wants_recursive = (
                os.path.isdir(resolved)
                or bool(re.search(r"\b(folder|folders|directory|directories|dir|dirs)\b", user_input, re.IGNORECASE))
            )
            if wants_recursive and not re.search(r"\s-[a-zA-Z]*[rR]", raw_cmd):
                raw_cmd = "cp -r " + raw_cmd[3:]

    safe_params = {}
    for k, v in updated.items():
        s = str(v)
        if any(ch.isspace() or ch in "\"'()$&;|<>*?" for ch in s):
            if s.startswith("~/"):
                s = os.path.join(os.path.expanduser("~"), s[2:])
            safe_params[k] = shlex.quote(s)
        else:
            safe_params[k] = s

    if pattern.get("id") in ("show_ip_address", "show_network_interfaces") and raw_cmd.startswith("ifconfig"):
        if not shutil.which("ifconfig") and shutil.which("ip"):
            raw_cmd = raw_cmd.replace("ifconfig", "ip addr show", 1)

    if raw_cmd == "free -h" and not shutil.which("free") and shutil.which("vm_stat"):
        raw_cmd = "vm_stat"

    final_cmd = _resolve_device_storage_paths(fill_params(raw_cmd, safe_params))
    return final_cmd, updated, None


_REQUIRE_BINARY_MAP = {
    "termux-api": "termux-battery-status",
    "iproute2": "ss",
    "openssh": "ssh",
    "nodejs": "node",
    "openjdk-21": "java",
    "mariadb": "mysqld",
}


def _check_pattern_requires(pattern: dict, mode: str) -> bool:
    """Ensure required Termux packages exist before running a matched command."""
    reqs = pattern.get("requires", [])
    if not reqs:
        return True
    for req in reqs:
        bin_name = _REQUIRE_BINARY_MAP.get(req, req)
        if _resolve_executable(bin_name) or pkg_is_installed(req):
            continue
        print(f"\n  {ui.YELLOW}⚠  This requires '{req}', which isn't installed yet.{ui.RESET}")
        if sys.stdin.isatty() and ui.confirm(f"Install '{req}' now?"):
            code = run_interactive(adapt_pkg_command(f"pkg install {shlex.quote(req)} -y"))
            if code == 0:
                ui.print_success(f"Installed '{req}'.", mode)
                continue
        ui.print_info(f"You can install it anytime by typing: install {req}")
        return False
    return True


def _execute_matched_pattern(pattern: dict, params: dict, user_input: str,
                             mode: str, session, brand: str = "") -> None:
    """Resolve parameters, check safety, confirm if needed, and run a matched pattern."""
    resolved_params = _resolve_self_copy_param(user_input, pattern, params, session.get_cwd())
    if any(re.fullmatch(r"<\w+>", str(v)) for v in resolved_params.values()):
        prompted = _prompt_missing_params(pattern, resolved_params)
        if prompted is None:
            return
        resolved_params = prompted

    command, resolved_params, prep_err = _prepare_pattern_command(
        user_input, pattern, resolved_params, session.get_cwd()
    )
    if prep_err:
        ui.print_info(prep_err)
        return
    if "pkg install" in command or "pip install" in command:
        command, should_continue = _apply_package_intelligence(user_input, command, resolved_params, mode)
        if not should_continue:
            return
    command = adapt_pkg_command(command)
    if not _check_pattern_requires(pattern, mode):
        return
    safety = classify(command, session.to_safety_context())
    level  = safety["level"]
    if safety["hard_stop"]:
        ui.print_safety_warning("skull", safety["reason"])
        print(f"  {ui.RED}This command will not run.{ui.RESET}\n")
        return
    display = format_pre_run(pattern, mode, resolved_params)
    print()
    print(f"  {display['description']}")
    if display["show_command"]:
        if mode == "learner" and display["command_parts"]:
            ui.print_command_parts(command, display["command_parts"])
        else:
            ui.print_command(command, mode)
    if level != "green":
        ui.print_safety_warning(level, safety["reason"])
    if mode == "learner" and pattern.get("undo"):
        ui.print_info(f"Undo: {pattern['undo']}")
    notice = build_pre_task_notice(command, brand, mode)
    if notice:
        print(notice)
    if requires_pattern_confirmation(level, mode, command):
        confirmed = ui.confirm("Run this?", require_yes=requires_explicit_yes(level))
        if not confirmed:
            ui.print_info("Cancelled.")
            return

    if command.strip() == "cd -":
        code = _handle_builtin_cd("-", session)
        session.log_command(user_input or pattern["id"], command, code)
        if code == 0:
            ui.print_success(f"Now in {session.get_cwd()}", mode)
        return

    try:
        cmd_head = shlex.split(command)[0].lower() if command.strip() else ""
    except ValueError:
        cmd_head = ""

    if sys.stdin.isatty() and (
        cmd_head in _INTERACTIVE_COMMANDS
        or cmd_head in ("watch", "tsu", "nethogs")
        or "nethogs" in command
        or command.strip() in ("python3", "python")
    ):
        code = run_interactive(command, cwd=session.get_cwd())
        exec_result = {"stdout": "", "stderr": "", "exit_code": code, "translated_error": "", "timed_out": False}
    else:
        exec_result = run(command, cwd=session.get_cwd())

    if exec_result["exit_code"] == 0:
        cur_cwd = session.get_cwd()
        new_cwd = resolve_new_cwd(command, cur_cwd)
        if new_cwd != cur_cwd:
            session.update_cwd(new_cwd)
            try:
                os.chdir(new_cwd)
            except OSError:
                pass
        if "pkg install" in command:
            parts = command.split()
            if len(parts) >= 3:
                session.track_installed(parts[2])
    session.log_command(user_input or pattern["id"], command, exec_result["exit_code"])
    ui.print_result(exec_result["stdout"], exec_result["stderr"],
                    exec_result["exit_code"], mode, exec_result["translated_error"],
                    command=command)
    if exec_result["exit_code"] == 0 and not exec_result["stdout"].strip():
        ui.print_success("Done.", mode)


def process_match(user_input: str, mode: str) -> None:
    session = get_session()
    profile = load_profile()
    brand   = profile.get("brand", "")
    rb = explain_scenario(user_input, mode, brand)
    if rb:
        print(f"\n{ui.CYAN}  💡 VERNUX knows this:{ui.RESET}")
        for line in rb.splitlines():
            print(f"  {line}")
        print()
    if try_question_lookup(user_input, mode, direct_only=True):
        return
    raw_parts = user_input.strip().split()
    if raw_parts:
        alias_key = (
            raw_parts[1].lower()
            if len(raw_parts) >= 2 and raw_parts[0].lower() in {"launch", "start"}
            else raw_parts[0].lower()
        )
        if alias_key in _APP_LAUNCH_ALIASES and not _resolve_executable(_APP_LAUNCH_ALIASES[alias_key]):
            ui.print_info(f"Cannot open '{alias_key}': '{_APP_LAUNCH_ALIASES[alias_key]}' was not found on PATH.")
            return
    result = match(user_input)
    if not result["found"]:
        # Priority 1: offline question/documentation lookup
        if try_question_lookup(user_input, mode):
            return
        # Priority 2: built-in dictionary & library auto-suggest (100% offline)
        if library_auto_suggest(user_input, mode):
            return
        # If Reality Bridge already answered the user's question, stop cleanly
        if rb:
            return
        # Priority 3: close recipe or fuzzy pattern candidates ("did you mean?")
        recipe_hints = suggest_recipes(user_input)
        if recipe_hints:
            print(f"\n  {ui.CYAN}📋 Related recipes:{ui.RESET}")
            for rec in recipe_hints[:2]:
                print(f"  {ui.CYAN}▶{ui.RESET}  {ui.BOLD}{rec['triggers'][0]}{ui.RESET}"
                      f"  {ui.GRAY}— {rec.get('description', '')[:55]}{ui.RESET}")
            print()
            return
        if result["candidates"]:
            session.last_candidates = result["candidates"][:3]
            ui.print_did_you_mean(session.last_candidates)
        else:
            tip = "try: explain <command>, library search <term>, or recipes"
            ui.print_info(f"I don't know how to do that yet. {tip}.")
        return
    _execute_matched_pattern(result["pattern"], result["params"], user_input, mode, session, brand)




# ---------------------------------------------------------------------------
# Library browser
# ---------------------------------------------------------------------------

def handle_library(args_str: str, mode: str):
    """
    Offline command library browser.

    library                   — show library status + usage
    library <command>         — full entry for a command
    library search <term>     — keyword search
    library category <name>   — list commands in a category
    library categories        — list all categories
    library related <command> — find commands in same category
    """
    from modules.explainer import (
        lookup, list_categories, list_commands,
        library_available, library_size, search_commands as lib_search,
        explain as lib_explain,
    )

    args = args_str.strip()

    # ── No args: status + usage ───────────────────────────────────────────
    if not args or args in ("help", "?"):
        lib_count = library_size()
        if lib_count:
            print(f"\n  {ui.CYAN}{ui.BOLD}📚 Command Library{ui.RESET}  {ui.GREEN}●{ui.RESET} {lib_count} commands, 100% offline")
        else:
            print(f"\n  {ui.CYAN}{ui.BOLD}📚 Command Library{ui.RESET}  {ui.RED}●{ui.RESET} not built yet")
            print(f"  {ui.GRAY}Build it: python3 tools/build_library_tldr.py  (or run: vernux update){ui.RESET}\n")
            return
        cats = list_categories()
        cat_preview = ", ".join(sorted(cats)[:8])
        print(f"  {ui.GRAY}{len(cats)} categories: {cat_preview}...{ui.RESET}\n")
        print(f"  {ui.BOLD}Usage:{ui.RESET}")
        rows = [
            ("library grep",           "full entry for any command"),
            ("library search <term>",  "keyword search across all commands"),
            ("library category files", "list commands in a category"),
            ("library categories",     "list all categories"),
            ("library related grep",   "find commands in the same category"),
        ]
        for cmd, desc in rows:
            print(f"  {ui.CYAN}{cmd:<32}{ui.RESET} {ui.GRAY}{desc}{ui.RESET}")
        print()
        return

    # ── categories ────────────────────────────────────────────────────────
    if args in ("categories", "cats"):
        cats = list_categories()
        print(f"\n  {ui.CYAN}{ui.BOLD}Library Categories ({len(cats)}){ui.RESET}\n")
        for cat in sorted(cats):
            cmds = list_commands(category=cat)
            print(f"  {ui.BOLD}{cat:<16}{ui.RESET}  {ui.GRAY}{len(cmds):3d} commands{ui.RESET}")
        print()
        return

    # ── category <name> ───────────────────────────────────────────────────
    if args.startswith(("category ", "cat ")):
        cat  = args.split(" ", 1)[1].strip()
        cmds = sorted(list_commands(category=cat))
        if not cmds:
            print(f"\n  {ui.GRAY}No commands found for category '{cat}'.{ui.RESET}")
            cats = list_categories()
            print(f"  Available: {', '.join(sorted(cats))}{ui.RESET}\n")
            return
        print(f"\n  {ui.CYAN}{ui.BOLD}{cat.upper()} — {len(cmds)} commands{ui.RESET}\n")
        col_w = 20
        cols  = 4
        for i in range(0, len(cmds), cols):
            row = cmds[i:i + cols]
            print("  " + "".join(f"{c:<{col_w}}" for c in row))
        print()
        return

    # ── search <term> ─────────────────────────────────────────────────────
    if args.startswith(("search ", "find ")):
        query   = args.split(" ", 1)[1].strip()
        results = lib_search(query)
        if not results:
            print(f"\n  {ui.GRAY}No results for '{query}'.{ui.RESET}\n")
            return
        print(f"\n  {ui.CYAN}Results for '{query}'  ({len(results)} found){ui.RESET}\n")
        for name, desc in results[:15]:
            entry  = lookup(name)
            cat    = entry.get("category", "") if entry else ""
            cat_tag = f"  {ui.GRAY}[{cat}]{ui.RESET}" if cat else ""
            print(f"  {ui.BOLD}{name:<22}{ui.RESET}{cat_tag}")
            if desc:
                print(f"  {ui.GRAY}  {desc[:72]}{ui.RESET}")
        print()
        return

    # ── related <command> ─────────────────────────────────────────────────
    if args.startswith(("related ", "rel ")):
        cmd_name = args.split(" ", 1)[1].strip()
        entry    = lookup(cmd_name)
        if not entry:
            print(f"\n  {ui.GRAY}'{cmd_name}' not found in library.{ui.RESET}\n")
            return
        cat = entry.get("category", "")
        if not cat:
            print(f"\n  {ui.GRAY}No category info for '{cmd_name}'.{ui.RESET}\n")
            return
        cmds = sorted(c for c in list_commands(category=cat) if c != cmd_name)
        print(f"\n  {ui.CYAN}Related to '{cmd_name}'  (category: {cat}){ui.RESET}\n")
        col_w = 20
        cols  = 4
        for i in range(0, len(cmds), cols):
            row = cmds[i:i + cols]
            print("  " + "".join(f"{c:<{col_w}}" for c in row))
        print()
        return

    # ── default: look up a specific command ──────────────────────────────
    entry = lookup(args)
    if not entry:
        close = lib_search(args)
        if close:
            print(f"\n  {ui.GRAY}'{args}' not found. Similar commands:{ui.RESET}")
            for name, desc in close[:5]:
                print(f"  {ui.CYAN}▸{ui.RESET}  {ui.BOLD}{name:<22}{ui.RESET} {ui.GRAY}{desc[:60]}{ui.RESET}")
            print(f"\n  {ui.GRAY}Try: library {close[0][0]}{ui.RESET}\n")
        else:
            hint = "run: python3 tools/build_library_tldr.py" if not library_available() else "try: library search <term>"
            print(f"\n  {ui.GRAY}'{args}' not found. ({hint}){ui.RESET}\n")
        return

    # Rich command card
    result = lib_explain(args, mode)
    cat    = entry.get("category", "")
    if cat and mode != "pro":
        result += f"\n\n  {ui.GRAY}Related: library related {args}{ui.RESET}"
    print()
    print(result)
    print()


# ---------------------------------------------------------------------------
# Stats (session summary)
# ---------------------------------------------------------------------------
def handle_stats(mode: str):
    session  = get_session()
    summary  = session.get_session_summary()
    profile  = load_profile()
    patterns = load_patterns()
    recipes  = load_recipes()
    sh_stat  = get_shell_status()
    print()
    print(f"  {ui.BOLD}VERNUX Session Stats{ui.RESET}")
    print(f"  {ui.GRAY}{'─' * 38}{ui.RESET}")
    print(f"  Commands run this session : {summary['commands_run']}")
    print(f"  Packages installed        : {len(summary['packages_installed'])}")
    if summary['packages_installed']:
        print(f"  {ui.GRAY}    {', '.join(summary['packages_installed'][:5])}{ui.RESET}")
    print(f"  Current directory         : {summary['cwd']}")
    print(f"  {ui.GRAY}{'─' * 38}{ui.RESET}")
    print(f"  VERNUX version : v{VERSION} — {PHASE_NAME}")
    print(f"  Mode / Theme   : {config_get('mode','noob').upper()} / {config_get('theme','vernux')}")
    print(f"  Permanent shell: {'enabled' if sh_stat['enabled'] else 'disabled'}")
    print(f"  Patterns loaded: {len(patterns)}")
    print(f"  Recipes loaded : {len(recipes)}")
    ram = profile.get('ram', {}).get('total_gb', 0)
    tier = profile.get('tier', '?')
    print(f"  Device         : {profile.get('brand','?').capitalize()}, {ram:.1f}GB RAM ({tier})")
    if library_available():
        print(f"  Command library: {library_size()} commands (100% offline)")
    else:
        print(f"  Command library: not built  (run: python3 tools/build_library_tldr.py)")
    print()


# ---------------------------------------------------------------------------
# Theme & permanent shell management
# ---------------------------------------------------------------------------
def handle_theme(args_str: str, mode: str) -> str:
    """List, preview, or switch VERNUX prompt theme. Returns active theme name."""
    target = args_str.strip().lower()
    current = config_get("theme", "vernux")
    session = get_session()

    if not target or target in ("list", "preview"):
        print(f"\n  {ui.BOLD}VERNUX Prompt Themes{ui.RESET} (current: {ui.CYAN}{current}{ui.RESET})\n")
        for key, info in THEMES.items():
            mark = f"{ui.GREEN}●{ui.RESET}" if key == current else " "
            sample_lines = render_prompt(mode, key, cwd=session.get_cwd(), for_readline=False).splitlines()
            print(f"  {mark} {ui.BOLD}{key:<10}{ui.RESET} {ui.GRAY}{info['description']}{ui.RESET}")
            for sline in sample_lines:
                print(f"      {sline}")
        print(f"\n  {ui.GRAY}Switch: theme <name>   (e.g. theme robby, theme power, theme minimal){ui.RESET}\n")
        return current

    if target not in THEMES:
        available = ", ".join(THEMES.keys())
        ui.print_error(f"Unknown theme '{target}'. Choose: {available}")
        return current

    set_value("theme", target)
    ui.print_success(f"Theme set to '{target}'.", mode)
    return target


def handle_shell(args_str: str, mode: str):
    """Manage VERNUX permanent Termux auto-launch integration."""
    action = (args_str.strip().lower().split() or ["status"])[0]

    if action in ("enable", "on", "install"):
        updated = install_shell_integration()
        print()
        ui.print_success("VERNUX permanent shell enabled!", mode)
        for path in updated:
            print(f"  {ui.GRAY}Hook added to: {path}{ui.RESET}")
        print(f"  {ui.GRAY}New Termux sessions will start directly in VERNUX.{ui.RESET}")
        print(f"  {ui.GRAY}Tip: type 'exit' anytime to drop back to raw Zsh/Bash.{ui.RESET}\n")
        return

    if action in ("disable", "off", "remove", "uninstall"):
        removed = remove_shell_integration()
        print()
        if removed:
            ui.print_success("VERNUX permanent shell disabled.", mode)
            for path in removed:
                print(f"  {ui.GRAY}Removed hook from: {path}{ui.RESET}")
        else:
            ui.print_info("Permanent shell hook was not installed.")
        print()
        return

    status = get_shell_status()
    state = f"{ui.GREEN}enabled{ui.RESET}" if status["enabled"] else f"{ui.GRAY}disabled{ui.RESET}"
    print(f"\n  {ui.BOLD}Permanent Termux Shell:{ui.RESET} {state}")
    for path in status["targets"]:
        present = "active hook" if path in status["files"] else "not hooked"
        print(f"  {ui.GRAY}  {path} ({present}){ui.RESET}")
    print(f"\n  {ui.GRAY}Use: vernux shell enable   |   vernux shell disable{ui.RESET}\n")


# ---------------------------------------------------------------------------
# Help
# ---------------------------------------------------------------------------
def print_help(mode: str):
    recipes  = load_recipes()
    patterns = load_patterns()
    theme    = config_get("theme", "vernux")
    print()
    print(f"{ui.BOLD}  VERNUX v{VERSION} — {mode.upper()} mode | theme: {theme} (100% offline){ui.RESET}")
    lib_count = library_size()
    if lib_count:
        print(f"  {ui.GREEN}📚 Library: {lib_count} commands (Linux Command Library + tldr-pages){ui.RESET}")
    else:
        print(f"  {ui.GRAY}📚 Library: not built — run: python3 tools/build_library_tldr.py{ui.RESET}")
    print(f"  {ui.GRAY}{len(patterns)} patterns, {len(recipes)} recipes, native shell passthrough{ui.RESET}")
    print()
    print("  Say what you want in plain English OR run any real shell command:")
    for ex in ["files", "space", "open downloads", "make folder myapp",
               "go back", "open antigravity", "what is grep", "push my project to github"]:
        print(f"  {ui.GRAY}>{ui.RESET}  {ex}")
    print()
    print(f"  {ui.BOLD}Recipes:{ui.RESET}")
    for r in recipes[:5]:
        print(f"  {ui.CYAN}>{ui.RESET}  {r['triggers'][0]}")
    print(f"  {ui.GRAY}  type 'recipes' for all {len(recipes)}{ui.RESET}")
    print()
    print(f"  {ui.BOLD}Commands:{ui.RESET}")
    for cmd, desc in [
        ("explain <cmd>",         "explain any command, phrase, or 'explain last'"),
        ("learn mode / teach me", "show every real command + breakdown before running"),
        ("vernux doctor",         "health check (20 checks)"),
        ("vernux update",        "update VERNUX + offline data"),
        ("vernux stats",         "session summary"),
        ("vernux explain <cmd>", "explain any command"),
        ("vernux config mode",   "noob / learner / pro"),
        ("vernux theme [name]",  "switch prompt theme (vernux/robby/power/minimal)"),
        ("vernux shell enable",  "make VERNUX permanent in Termux on startup"),
        ("vernux recipes",       "list all recipes"),
        ("vernux library <cmd>",       "look up any command offline"),
        ("vernux library search <term>","keyword search across library"),
        ("!<cmd> / ?<query>",    "force raw shell command / force VERNUX lookup"),
        ("vernux --version",     "show version"),
    ]:
        print(f"  {ui.CYAN}{cmd:<30}{ui.RESET} {ui.GRAY}{desc}{ui.RESET}")
    print()


def print_recipes_list():
    recipes = load_recipes()
    print(f"\n  {ui.BOLD}Built-in Recipes ({len(recipes)}):{ui.RESET}\n")
    for r in recipes:
        print(f"  {ui.CYAN}▶{ui.RESET}  {r['triggers'][0]:<42} {ui.GRAY}~{r.get('estimated_minutes','?')} min{ui.RESET}")
    print()


# ---------------------------------------------------------------------------
# CLI routing
# ---------------------------------------------------------------------------
def handle_update(mode: str):
    print(f"\n  {ui.CYAN}🔄 Checking for updates...{ui.RESET}\n")
    results = run_full_update(verbose=True)

    ver_info = results.get("version_check", {})
    code     = results.get("code_update", {})
    pkg      = results.get("pkg_cache", {})
    patterns = results.get("patterns", {})
    recipes  = results.get("recipes", {})
    library  = results.get("library", {})

    # Version / code
    if ver_info.get("available"):
        if code.get("ok"):
            print(f"  {ui.GREEN}✔{ui.RESET}  Code updated → v{ver_info.get('latest_version', '?')}")
        else:
            print(f"  {ui.YELLOW}⚠{ui.RESET}  Code update failed: {code.get('message', 'unknown error')}")
    else:
        print(f"  {ui.GREEN}✔{ui.RESET}  Already up to date (v{ver_info.get('current_version', '?')})")

    # Data files
    for label, res in [("Package cache", pkg), ("Patterns", patterns), ("Recipes", recipes), ("Command library", library)]:
        if res and res.get("ok"):
            print(f"  {ui.GREEN}✔{ui.RESET}  {label} refreshed")
        elif res:
            print(f"  {ui.YELLOW}⚠{ui.RESET}  {label}: {res.get('message', 'skipped')}")

    print()
    if mode == "noob":
        print(f"  {ui.GRAY}VERNUX is ready to use.{ui.RESET}\n")
    else:
        print(f"  {ui.GRAY}Update complete.{ui.RESET}\n")


def handle_cli_args(args: list) -> bool:
    if not args:
        return False
    cmd = args[0].lower()

    if cmd == "doctor":
        checks = run_all_checks()
        ui.print_doctor_report(checks)
        return True

    if cmd == "quick-doctor":
        checks = run_quick_checks()
        ui.print_doctor_report(checks)
        return True

    if cmd == "update":
        handle_update(config_get("mode", "noob"))
        return True

    if cmd == "stats":
        handle_stats(config_get("mode", "noob"))
        return True

    if cmd == "config":
        if len(args) >= 3 and args[1].lower() == "mode":
            new_mode = args[2].lower()
            if new_mode in ("noob", "learner", "pro"):
                set_value("mode", new_mode)
                print(f"\n  {ui.GREEN}✔{ui.RESET}  Mode → {ui.BOLD}{new_mode.upper()}{ui.RESET}\n")
            else:
                print(f"\n  {ui.RED}✗{ui.RESET}  Unknown mode. Choose: noob, learner, pro\n")
        else:
            cfg = load_config()
            lib_count = library_size()
            print(f"\n  Mode      : {ui.BOLD}{cfg.get('mode','noob').upper()}{ui.RESET}")
            print(f"  Theme     : {cfg.get('theme', 'vernux')}")
            print(f"  Version   : v{VERSION} ({PHASE_NAME})")
            print(f"  Library   : {f'{lib_count} commands' if lib_count else 'not built'}")
            print(f"  First run : {cfg.get('first_run', False)}\n")
        return True

    if cmd == "theme":
        handle_theme(" ".join(args[1:]), config_get("mode", "noob"))
        return True

    if cmd == "shell":
        handle_shell(" ".join(args[1:]), config_get("mode", "noob"))
        return True

    if cmd == "explain":
        handle_explain(" ".join(args[1:]), config_get("mode", "noob"))
        return True

    if cmd == "recipes":
        print_recipes_list()
        return True

    if cmd in ("--version", "-v", "version"):
        print(f"\n  VERNUX v{VERSION} — {PHASE_NAME}\n")
        return True

    if cmd in ("library", "lib"):
        handle_library(" ".join(args[1:]), config_get("mode", "learner"))
        return True

    if cmd in ("--help", "-h", "help"):
        print_help(config_get("mode", "noob"))
        return True

    return False


# ---------------------------------------------------------------------------
# Shell-mode routing (native passthrough + built-in cd/env + plain English)
# ---------------------------------------------------------------------------
_INTERACTIVE_COMMANDS = {
    "nano", "vim", "nvim", "vi", "micro", "emacs", "htop", "top", "btop",
    "less", "more", "man", "tmux", "screen", "ssh", "sftp", "ftp",
    "sqlite3", "gdb", "zsh", "bash", "sh", "fish",
}
_BARE_REPL_COMMANDS = {"python", "python3", "node", "irb", "php"}
_PROSE_AMBIGUOUS_CMDS = {
    "install", "make", "find", "clear", "test", "which", "type", "date", "time",
    "watch", "touch", "head", "tail", "cut", "sort", "split", "free", "who",
    "id", "kill", "cat", "zip", "unzip", "rm", "cp", "mv", "mkdir", "ls",
    "grep", "diff", "patch", "tar", "git", "pkg", "pip", "curl", "wget",
    "ping", "echo", "df", "du", "ps", "pwd", "file", "stat", "sync", "sleep",
    "read", "write", "open", "reset", "history", "alias", "ip",
}
_NATIVE_GIT_SUBCMDS = {
    "add", "branch", "checkout", "commit", "diff", "fetch", "init", "log",
    "merge", "pull", "push", "rebase", "remote", "reset", "restore", "show",
    "stash", "status", "switch", "tag",
}
_APP_LAUNCH_ALIASES = {
    "antigravity": "agy",
    "agy": "agy",
}
_OPEN_PATTERN_KEYWORDS = {
    "folder", "folders", "directory", "directories", "dir", "dirs",
    "file", "files", "ports", "port", "bashrc", "sqlite", "python",
}
_SHELL_OP_RE = re.compile(r"(\|\||&&|[|;<>`]|\$\()")


def _get_elf_interp(path: str) -> str | None:
    """Return the PT_INTERP dynamic linker path for an ELF64 binary, or None."""
    try:
        with open(path, "rb") as f:
            ehdr = f.read(64)
            if len(ehdr) < 64 or ehdr[:4] != b"\x7fELF" or ehdr[4] != 2:
                return None
            endian = "<" if ehdr[5] == 1 else ">"
            e_phoff = struct.unpack(endian + "Q", ehdr[32:40])[0]
            e_phentsize, e_phnum = struct.unpack(endian + "HH", ehdr[54:58])
            if e_phentsize < 56 or e_phnum > 128:
                return None
            f.seek(e_phoff)
            for _ in range(e_phnum):
                ph = f.read(e_phentsize)
                if len(ph) < 56:
                    break
                p_type, _, p_offset, _, _, p_filesz = struct.unpack(endian + "IIQQQQ", ph[:40])
                if p_type == 3 and 0 < p_filesz <= 512:
                    f.seek(p_offset)
                    return f.read(p_filesz).rstrip(b"\x00").decode("utf-8", errors="replace")
    except OSError:
        return None
    return None


def _is_runnable_executable(path: str) -> bool:
    """Return True if path is executable and its ELF interpreter or shebang exists."""
    if not path or not os.path.isfile(path) or not os.access(path, os.X_OK):
        return False
    interp = _get_elf_interp(path)
    if interp is not None:
        return os.path.exists(interp)
    try:
        with open(path, "rb") as f:
            head = f.read(256)
        if head.startswith(b"#!"):
            line = head[2:].split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
            if line:
                interp_bin = line.split()[0]
                if os.path.isabs(interp_bin) and not os.path.exists(interp_bin):
                    return False
    except OSError:
        return False
    return True


def _resolve_executable(name: str) -> str | None:
    """Find a runnable executable for name, skipping broken shadowed binaries in PATH."""
    if not name:
        return None
    first_hit = shutil.which(name)
    if not first_hit:
        return None
    if _is_runnable_executable(first_hit):
        return first_hit

    seen = {os.path.abspath(first_hit)}
    search_dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    prefix = os.environ.get("PREFIX", "")
    if prefix:
        search_dirs.append(os.path.join(prefix, "bin"))
    for directory in search_dirs:
        cand = os.path.join(directory, name)
        abs_cand = os.path.abspath(cand)
        if abs_cand in seen:
            continue
        seen.add(abs_cand)
        if _is_runnable_executable(cand):
            return cand

    # Preserve shutil.which() mock behavior in unit tests when path does not exist on disk
    return None if os.path.exists(first_hit) else first_hit


def _format_native_invocation(
    cmd_name: str, resolved_exe: str, rest: list[str], raw_text: str | None = None
) -> str:
    """Build a runnable shell command, bypassing broken shadowed binaries on PATH."""
    default_hit = shutil.which(cmd_name)
    if raw_text is not None and default_hit == resolved_exe:
        return raw_text
    exe_token = resolved_exe if resolved_exe != default_hit else cmd_name
    return shlex.join([exe_token, *rest])


def _classify_open_or_launch(tokens: list[str], cwd: str, raw_text: str) -> tuple[str, str] | None:
    """Route app aliases and 'open <target>' to native launch, editor, or folder change."""
    if not tokens:
        return None
    first_low = tokens[0].lower()

    if first_low in _APP_LAUNCH_ALIASES:
        exe_name = _APP_LAUNCH_ALIASES[first_low]
        resolved = _resolve_executable(exe_name)
        if resolved:
            keep_raw = raw_text if first_low == exe_name else None
            return "native_shell", _format_native_invocation(exe_name, resolved, tokens[1:], keep_raw)
        return "vernux", raw_text

    if len(tokens) >= 2 and first_low in {"open", "launch", "start", "run"}:
        target, rest = tokens[1], tokens[2:]
        target_low = target.lower()

        if target_low in _APP_LAUNCH_ALIASES:
            exe_name = _APP_LAUNCH_ALIASES[target_low]
            resolved = _resolve_executable(exe_name)
            if resolved:
                return "native_shell", _format_native_invocation(exe_name, resolved, rest)
            return "vernux", raw_text

        if first_low != "open" or target_low in _OPEN_PATTERN_KEYWORDS:
            return None

        expanded = os.path.expanduser(target)
        target_path = expanded if os.path.isabs(expanded) else os.path.normpath(os.path.join(cwd, expanded))
        if os.path.isdir(target_path):
            return "vernux", raw_text

        if len(tokens) == 2 and os.path.isfile(target_path):
            try:
                editor_parts = shlex.split(os.environ.get("EDITOR", ""))
            except ValueError:
                editor_parts = []
            editor_candidates = ([editor_parts[0]] if len(editor_parts) == 1 else []) + ["nano", "vi"]
            for candidate_editor in editor_candidates:
                ed_resolved = _resolve_executable(candidate_editor)
                if ed_resolved:
                    return "native_shell", _format_native_invocation(candidate_editor, ed_resolved, [target])

        if target_low not in _PROSE_AMBIGUOUS_CMDS:
            resolved = _resolve_executable(target)
            if resolved:
                return "native_shell", _format_native_invocation(target, resolved, rest)

    return None


def classify_shell_input(user_input: str, cwd: str | None = None) -> tuple[str, str]:
    """
    Classify interactive prompt input as built-in shell control, native CLI
    command passthrough, forced plain-English lookup, or standard VERNUX NLP.
    """
    text = user_input.strip()
    if not text:
        return "empty", ""

    if text.startswith("!"):
        return "forced_shell", text[1:].strip()

    ask_m = re.match(r"^(?:\?|ask)\s+(.+)$", text, re.IGNORECASE)
    if ask_m:
        return "forced_ask", ask_m.group(1).strip()

    cd_m = re.match(r"^cd(?:\s+(.*))?$", text)
    if cd_m:
        return "builtin_cd", (cd_m.group(1) or "").strip()

    if re.match(r"^(?:export\s+[A-Za-z_][A-Za-z0-9_]*=.*|unset\s+[A-Za-z_][A-Za-z0-9_]*)$", text):
        return "builtin_env", text

    # Keep natural-language questions in Vernux rather than letting bash execute them
    if _is_question(text):
        return "vernux", text

    if text.startswith(("./", "../", "/", "~/")) or _SHELL_OP_RE.search(text):
        return "native_shell", text

    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=\S+\s+\S+", text):
        return "native_shell", text

    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()

    if not tokens:
        return "vernux", text

    active_cwd = cwd or os.getcwd()
    open_route = _classify_open_or_launch(tokens, active_cwd, text)
    if open_route is not None:
        return open_route

    first_low = tokens[0].lower()
    if first_low in _INTERACTIVE_COMMANDS:
        resolved = _resolve_executable(tokens[0])
        if resolved:
            return "native_shell", _format_native_invocation(tokens[0], resolved, tokens[1:], text)
        return "native_shell", text

    if first_low in _BARE_REPL_COMMANDS and len(tokens) == 1:
        return "native_shell", text

    if len(tokens) == 1 and first_low in {"clear", "pwd", "ls", "whoami"}:
        return "native_shell", text

    resolved = _resolve_executable(tokens[0])
    if resolved:
        has_flags = bool(re.search(r"(?:^|\s)--?[A-Za-z0-9]", text))
        is_git_cli = first_low == "git" and len(tokens) >= 2 and tokens[1].lower() in _NATIVE_GIT_SUBCMDS
        if first_low not in _PROSE_AMBIGUOUS_CMDS or has_flags or is_git_cli:
            return "native_shell", _format_native_invocation(tokens[0], resolved, tokens[1:], text)

    return "vernux", text


def _handle_builtin_cd(arg: str, session) -> int:
    """Change directory in-process and update session CWD history."""
    target_raw = arg.strip().strip("'\"")
    cur_cwd = session.get_cwd()
    prev_cwd = getattr(session, "_prev_cwd", cur_cwd)

    if not target_raw or target_raw == "~":
        candidate = os.path.expanduser("~")
    elif target_raw == "-":
        candidate = prev_cwd if prev_cwd != cur_cwd else os.path.dirname(os.path.normpath(cur_cwd))
        print(f"  {ui.GRAY}{candidate}{ui.RESET}")
    else:
        expanded = os.path.expanduser(target_raw)
        candidate = expanded if os.path.isabs(expanded) else os.path.normpath(os.path.join(cur_cwd, expanded))

    if os.path.isdir(candidate):
        session.update_cwd(candidate)
        try:
            os.chdir(candidate)
        except OSError:
            pass
        cd_cmd = f"cd {target_raw}".strip() if target_raw else "cd"
        session.log_command(cd_cmd, cd_cmd, 0)
        return 0

    ui.print_error(f"No such directory: {target_raw}")
    session.last_exit_code = 1
    return 1


def _handle_builtin_env(command: str, session) -> int:
    """Apply export KEY=VAL / unset KEY inside the VERNUX session."""
    exp_m = re.match(r"^export\s+([A-Za-z_][A-Za-z0-9_]*)=(.*)$", command.strip())
    if exp_m:
        val = exp_m.group(2).strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        os.environ[exp_m.group(1)] = os.path.expandvars(val)
        session.last_exit_code = 0
        return 0

    uns_m = re.match(r"^unset\s+([A-Za-z_][A-Za-z0-9_]*)$", command.strip())
    if uns_m:
        os.environ.pop(uns_m.group(1), None)
        session.last_exit_code = 0
        return 0

    session.last_exit_code = 1
    return 1


def _execute_native_command(command: str, mode: str, session) -> int:
    """Run a native shell command through VERNUX's safety shield with live TTY."""
    if not command:
        return 0

    safety = classify(command, session.to_safety_context())
    level = safety["level"]
    if safety["hard_stop"]:
        ui.print_safety_warning("skull", safety["reason"])
        print(f"  {ui.RED}This command will not run.{ui.RESET}\n")
        session.last_exit_code = 1
        return 1

    needs_confirm = (
        level in ("red", "skull")
        or (level == "yellow" and (mode == "noob" or bool(re.search(r"\brm\b", command))))
    )
    if needs_confirm:
        ui.print_safety_warning(level, safety["reason"])
        if not ui.confirm("Run this command?", require_yes=requires_explicit_yes(level)):
            ui.print_info("Cancelled.")
            session.last_exit_code = 1
            return 1

    code = run_interactive(command, cwd=session.get_cwd())
    session.log_command(command, command, code)
    return code


# ---------------------------------------------------------------------------
# REPL
# ---------------------------------------------------------------------------
def repl(mode: str):
    patterns = load_patterns()
    recipes  = load_recipes()
    lib_cnt  = library_size()
    theme    = config_get("theme", "vernux")
    session  = get_session()
    rl_on    = sys.stdin.isatty() and setup_readline(session.get_cwd)

    lib_str  = f", {lib_cnt} library cmds" if lib_cnt else ""
    shell_note = " | exit → shell" if os.environ.get("VERNUX_ACTIVE") else ""
    print(f"  {ui.GRAY}VERNUX v{VERSION} — {mode.upper()} | theme: {theme} — "
          f"{len(patterns)} patterns, {len(recipes)} recipes{lib_str}{shell_note}. "
          f"'help' or 'exit'.{ui.RESET}\n")

    while True:
        prompt = render_prompt(
            mode=mode,
            theme=theme,
            cwd=session.get_cwd(),
            last_exit=session.last_exit_code,
            for_readline=rl_on,
        )
        try:
            user_input = input(prompt).strip()
        except (KeyboardInterrupt, EOFError):
            print(f"\n  {ui.GRAY}Goodbye.{ui.RESET}\n")
            break

        if not user_input:
            continue
        lower = user_input.lower()

        if session.last_candidates and user_input in ("1", "2", "3"):
            idx = int(user_input) - 1
            if idx < len(session.last_candidates):
                chosen = session.last_candidates[idx]
                session.last_candidates = []
                brand = load_profile().get("brand", "")
                _execute_matched_pattern(chosen, extract_params("", chosen), "", mode, session, brand)
                continue
        session.last_candidates = []

        if lower in ("exit", "quit", "bye", "q"):
            summary = session.get_session_summary()
            if summary["commands_run"] > 0:
                print(f"\n  {ui.GRAY}{summary['commands_run']} commands run this session. Goodbye.{ui.RESET}\n")
            else:
                print(f"\n  {ui.GRAY}Goodbye.{ui.RESET}\n")
            break

        if lower in ("help", "?", "h"):
            print_help(mode)
            continue
        if lower == "doctor":
            ui.print_doctor_report(run_all_checks())
            continue
        if lower == "quick-doctor":
            ui.print_doctor_report(run_quick_checks())
            continue
        if lower in ("update", "vernux update"):
            handle_update(mode)
            continue
        if lower in ("stats", "session stats"):
            handle_stats(mode)
            continue
        if lower in ("recipes", "list recipes"):
            print_recipes_list()
            continue
        if lower == "theme" or lower.startswith("theme "):
            arg = user_input.split(None, 1)[1] if " " in user_input else ""
            theme = handle_theme(arg, mode)
            continue
        if lower == "shell" or lower.startswith("shell "):
            arg = user_input.split(None, 1)[1] if " " in user_input else ""
            handle_shell(arg, mode)
            continue
        if lower in ("library", "lib") or lower.startswith(("library ", "lib ")):
            args_part = lower.split(None, 1)[1].strip() if " " in lower else ""
            handle_library(args_part, mode)
            continue

        if lower in ("explain", "explain last", "explain that", "what command ran", "what did that run", "show last command"):
            if lower == "explain":
                handle_explain("", mode, session=session)
            else:
                handle_explain_last(session, mode)
            continue

        # Inline explain (let 'what is ...' action questions like 'what is my ip' go through process_match)
        ex_m = re.match(r"^explain\s+(.+)$", lower)
        if ex_m:
            handle_explain(ex_m.group(1), mode, session=session)
            continue

        # Mode switch (explicit or beginner-friendly phrasing)
        _natural_mode_map = {
            "teach me": "learner",
            "i want to learn": "learner",
            "learn mode": "learner",
            "learning mode": "learner",
            "learner mode": "learner",
            "noob mode": "noob",
            "simple mode": "noob",
            "beginner mode": "noob",
            "pro mode": "pro",
            "expert mode": "pro",
        }
        sw = re.match(r"^(switch|change|use|set)\s+(?:to\s+)?(?:mode\s+)?(noob|learner|pro)(?:\s+mode)?$", lower)
        new_mode = sw.group(2) if sw else _natural_mode_map.get(lower)
        if new_mode:
            mode = new_mode
            set_value("mode", mode)
            ui.print_success(f"Switched to {mode.upper()} mode.", mode)
            if mode == "learner":
                print(f"  {ui.GRAY}From now on, you will see the real command and what each part means.{ui.RESET}")
                print(f"  {ui.GRAY}Type 'explain last' anytime or 'simple mode' to go back.{ui.RESET}\n")
            elif mode == "noob":
                print(f"  {ui.GRAY}Simple English mode active. Type 'explain last' or 'teach me' anytime to learn.{ui.RESET}\n")
            continue

        route, payload = classify_shell_input(user_input, cwd=session.get_cwd())
        if route == "builtin_cd":
            _handle_builtin_cd(payload, session)
            continue
        if route == "builtin_env":
            _handle_builtin_env(payload, session)
            continue
        if route in ("forced_shell", "native_shell"):
            _execute_native_command(payload, mode, session)
            continue

        # Forced ask or natural language → Recipe check → Patterns → Offline fallback
        query = payload if route == "forced_ask" else user_input
        profile = load_profile()
        brand   = profile.get("brand", "")
        recipe  = match_recipe(query.lower())
        if recipe:
            run_recipe(recipe, mode, brand)
            continue

        process_match(query, mode)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    args = sys.argv[1:]
    if handle_cli_args(args):
        return
    cfg = load_config()
    if cfg.get("first_run", True):
        first_run_setup()
        cfg = load_config()
    mode = cfg.get("mode", "noob")
    repl(mode)

if __name__ == "__main__":
    main()
