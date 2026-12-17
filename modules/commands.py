# =============================================================================
# modules/commands.py — Built-in Help, Explain, Library, Setup & Shell Commands
# Version: 0.9.2 | Phase 8 — Pure Data Engine
# =============================================================================

from __future__ import annotations

import os
import re
import sys

from modules import PHASE_NAME, VERSION, ui
from modules.config import get as config_get, load_config, save_config
from modules.context import get_session
from modules.device import build_profile, load_profile
from modules.explainer import (
    explain,
    library_available,
    library_size,
    list_categories,
    list_commands,
    lookup as lib_lookup,
    search_commands,
)
from modules.matcher import load_patterns, match
from modules.mode import _build_command_parts, get_description
from modules.packages import adapt_pkg_command
from modules.recipes import load_recipes
from modules.shell_router import _extract_topic, _is_question
from modules.theme import (
    THEMES,
    get_shell_status,
    install_shell_integration,
    remove_shell_integration,
    render_prompt,
)
from modules.updater import run_full_update


# ---------------------------------------------------------------------------
# First-run setup
# ---------------------------------------------------------------------------
def first_run_setup():
    """Run interactive first-time setup wizard and profile the user's device."""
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
    cfg["mode"] = mode
    cfg["first_run"] = False
    save_config(cfg)
    print()
    print(f"  {ui.GREEN}✔{ui.RESET}  Mode set to {ui.BOLD}{mode.upper()}{ui.RESET}")
    print()
    print("  📱 Profiling your device...")
    profile = build_profile()
    ui.print_device_card(profile)
    if profile.get("platform", "termux") == "termux" and not profile["storage"]["sdcard_available"]:
        print(f"  {ui.YELLOW}⚠  Storage not set up.{ui.RESET}")
        print(f"  {ui.GRAY}   Say: 'fix termux storage access' to set it up{ui.RESET}\n")
    print(f"  {ui.GREEN}✅ Setup complete.{ui.RESET} Type what you want to do.")
    print(f"  {ui.GRAY}   Type 'help' for examples. Type 'exit' to quit.{ui.RESET}\n")


# ---------------------------------------------------------------------------
# Explain & offline Q&A lookup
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


def handle_explain(args_str: str, mode: str, session=None, prepare_fn=None) -> bool:
    """
    Explain a command, last executed action, or search the offline knowledge base.
    Priority: explain last -> COMMAND_DICT -> library.json -> close search -> pattern match.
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

    search_m = re.match(r"^search\s+(.+)$", cmd, re.IGNORECASE)
    if search_m:
        query = search_m.group(1).strip()
        results = search_commands(query)
        if results:
            print(f"\n  {ui.CYAN}Commands matching '{query}':{ui.RESET}")
            for name, desc in results[:12]:
                print(f"  {ui.BOLD}{name:<22}{ui.RESET} {ui.GRAY}{desc}{ui.RESET}")
            print()
            return True
        print(f"\n  {ui.GRAY}No commands found for '{query}'.{ui.RESET}\n")
        return False

    result = explain(cmd, mode)
    not_found = (
        "I don't have offline documentation" in result
        or "not found in offline" in result
        or "not have offline" in result
    )

    if not not_found:
        print()
        print(result)
        print()
        return True

    close = search_commands(cmd)
    if close:
        print(f"\n  {ui.GRAY}No exact match for '{cmd}'. Similar commands:{ui.RESET}")
        for name, desc in close[:5]:
            print(f"  {ui.CYAN}▸{ui.RESET}  {ui.BOLD}{name:<22}{ui.RESET} {ui.GRAY}{desc[:60]}{ui.RESET}")
        print(f"\n  {ui.GRAY}Try: explain {close[0][0]}{ui.RESET}\n")
        return True

    pat_res = match(cmd)
    if pat_res.get("found"):
        pat = pat_res["pattern"]
        active_sess = session or get_session()
        if prepare_fn is None:
            from modules.pattern_runner import _prepare_pattern_command
            prepare_fn = _prepare_pattern_command
        real_cmd, _, _ = prepare_fn(cmd, pat, pat_res.get("params", {}), active_sess.get_cwd())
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

    print()
    print(result)
    print()
    return False


def _extract_command_tokens(user_input: str) -> list:
    """Pull candidate command tokens from natural language input."""
    stop = {
        "what", "does", "how", "to", "use", "do", "is", "the",
        "a", "an", "explain", "me", "i", "can", "want", "help",
        "with", "my", "about", "for", "should", "would", "like",
        "please", "could", "in", "of", "it", "this", "that",
        "tell", "show", "give", "let", "know", "make",
    }
    words = re.findall(r"[a-z0-9_\-\.]+", user_input.lower())
    return [w for w in words if w not in stop and len(w) > 1]


def try_question_lookup(user_input: str, mode: str, direct_only: bool = False) -> bool:
    """Answer natural-language questions using offline command documentation."""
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


def library_auto_suggest(user_input: str, mode: str) -> bool:
    """Check COMMAND_DICT and library.json when pattern matching finds no match."""
    tokens = _extract_command_tokens(user_input)
    if not tokens:
        return False

    for token in tokens:
        entry = lib_lookup(token)
        if entry:
            short = entry.get("short", entry.get(mode, entry.get("noob", "")))[:140]
            synopsis = entry.get("synopsis", token)
            examples = entry.get("examples", [])
            cat = entry.get("category", "")

            print(f"\n  {ui.CYAN}📚 Found in knowledge base:{ui.RESET}  {ui.BOLD}{token}{ui.RESET}"
                  + (f"  {ui.GRAY}[{cat}]{ui.RESET}" if cat else ""))
            print(f"  {ui.GRAY}{synopsis}{ui.RESET}")
            if short:
                print(f"\n  {short}")
            if examples:
                print(f"\n  {ui.GRAY}Example:{ui.RESET}  {examples[0]}")
            print(f"\n  {ui.GRAY}Full entry: library {token}  |  Explain: explain {token}{ui.RESET}\n")
            return True

    query = " ".join(tokens[:3])
    results = search_commands(query)
    if results:
        relevant = [
            (name, desc) for name, desc in results
            if any(t in name or t in desc.lower() for t in tokens)
        ]
        if relevant:
            print(f"\n  {ui.CYAN}📚 Suggestions for '{user_input}':{ui.RESET}\n")
            for name, desc in relevant[:4]:
                entry = lib_lookup(name)
                ex = entry.get("examples", [""])[0] if entry else ""
                print(f"  {ui.BOLD}{name:<22}{ui.RESET}  {ui.GRAY}{desc[:55]}{ui.RESET}")
                if ex:
                    print(f"  {ui.GRAY}  eg: {ex}{ui.RESET}")
            print(f"\n  {ui.GRAY}More: library search {query}{ui.RESET}\n")
            return True

    return False


# ---------------------------------------------------------------------------
# Library browser, stats, theme, shell, help, recipes, update
# ---------------------------------------------------------------------------
def handle_library(args_str: str, mode: str):
    """Offline command library browser."""
    args = args_str.strip()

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
        for cmd, desc in [
            ("library grep", "full entry for any command"),
            ("library search <term>", "keyword search across all commands"),
            ("library category files", "list commands in a category"),
            ("library categories", "list all categories"),
            ("library related grep", "find commands in the same category"),
        ]:
            print(f"  {ui.CYAN}{cmd:<32}{ui.RESET} {ui.GRAY}{desc}{ui.RESET}")
        print()
        return

    if args in ("categories", "cats"):
        cats = list_categories()
        print(f"\n  {ui.CYAN}{ui.BOLD}Library Categories ({len(cats)}){ui.RESET}\n")
        for cat in sorted(cats):
            cmds = list_commands(category=cat)
            print(f"  {ui.BOLD}{cat:<16}{ui.RESET}  {ui.GRAY}{len(cmds):3d} commands{ui.RESET}")
        print()
        return

    if args.startswith(("category ", "cat ")):
        cat = args.split(" ", 1)[1].strip()
        cmds = sorted(list_commands(category=cat))
        if not cmds:
            print(f"\n  {ui.GRAY}No commands found for category '{cat}'.{ui.RESET}")
            print(f"  Available: {', '.join(sorted(list_categories()))}{ui.RESET}\n")
            return
        print(f"\n  {ui.CYAN}{ui.BOLD}{cat.upper()} — {len(cmds)} commands{ui.RESET}\n")
        for i in range(0, len(cmds), 4):
            print("  " + "".join(f"{c:<20}" for c in cmds[i:i + 4]))
        print()
        return

    if args.startswith(("search ", "find ")):
        query = args.split(" ", 1)[1].strip()
        results = search_commands(query)
        if not results:
            print(f"\n  {ui.GRAY}No results for '{query}'.{ui.RESET}\n")
            return
        print(f"\n  {ui.CYAN}Results for '{query}'  ({len(results)} found){ui.RESET}\n")
        for name, desc in results[:15]:
            entry = lib_lookup(name)
            cat = entry.get("category", "") if entry else ""
            cat_tag = f"  {ui.GRAY}[{cat}]{ui.RESET}" if cat else ""
            print(f"  {ui.BOLD}{name:<22}{ui.RESET}{cat_tag}")
            if desc:
                print(f"  {ui.GRAY}  {desc[:72]}{ui.RESET}")
        print()
        return

    if args.startswith(("related ", "rel ")):
        cmd_name = args.split(" ", 1)[1].strip()
        entry = lib_lookup(cmd_name)
        if not entry:
            print(f"\n  {ui.GRAY}'{cmd_name}' not found in library.{ui.RESET}\n")
            return
        cat = entry.get("category", "")
        if not cat:
            print(f"\n  {ui.GRAY}No category info for '{cmd_name}'.{ui.RESET}\n")
            return
        cmds = sorted(c for c in list_commands(category=cat) if c != cmd_name)
        print(f"\n  {ui.CYAN}Related to '{cmd_name}'  (category: {cat}){ui.RESET}\n")
        for i in range(0, len(cmds), 4):
            print("  " + "".join(f"{c:<20}" for c in cmds[i:i + 4]))
        print()
        return

    entry = lib_lookup(args)
    if not entry:
        close = search_commands(args)
        if close:
            print(f"\n  {ui.GRAY}'{args}' not found. Similar commands:{ui.RESET}")
            for name, desc in close[:5]:
                print(f"  {ui.CYAN}▸{ui.RESET}  {ui.BOLD}{name:<22}{ui.RESET} {ui.GRAY}{desc[:60]}{ui.RESET}")
            print(f"\n  {ui.GRAY}Try: library {close[0][0]}{ui.RESET}\n")
        else:
            hint = "run: python3 tools/build_library_tldr.py" if not library_available() else "try: library search <term>"
            print(f"\n  {ui.GRAY}'{args}' not found. ({hint}){ui.RESET}\n")
        return

    result = explain(args, mode)
    cat = entry.get("category", "")
    if cat and mode != "pro":
        result += f"\n\n  {ui.GRAY}Related: library related {args}{ui.RESET}"
    print()
    print(result)
    print()


def handle_stats(mode: str):
    """Display session statistics and device/version overview."""
    session = get_session()
    summary = session.get_session_summary()
    profile = load_profile()
    patterns = load_patterns()
    recipes = load_recipes()
    sh_stat = get_shell_status()
    print()
    print(f"  {ui.BOLD}VERNUX Session Stats{ui.RESET}")
    print(f"  {ui.GRAY}{'─' * 38}{ui.RESET}")
    print(f"  Commands run this session : {summary['commands_run']}")
    print(f"  Packages installed        : {len(summary['packages_installed'])}")
    if summary["packages_installed"]:
        print(f"  {ui.GRAY}    {', '.join(summary['packages_installed'][:5])}{ui.RESET}")
    print(f"  Current directory         : {summary['cwd']}")
    print(f"  {ui.GRAY}{'─' * 38}{ui.RESET}")
    print(f"  VERNUX version : v{VERSION} — {PHASE_NAME}")
    print(f"  Mode / Theme   : {config_get('mode', 'noob').upper()} / {config_get('theme', 'vernux')}")
    print(f"  Permanent shell: {'enabled' if sh_stat['enabled'] else 'disabled'}")
    print(f"  Patterns loaded: {len(patterns)}")
    print(f"  Recipes loaded : {len(recipes)}")
    ram = profile.get("ram", {}).get("total_gb", 0)
    tier = profile.get("tier", "?")
    print(f"  Device         : {profile.get('brand', '?').capitalize()}, {ram:.1f}GB RAM ({tier})")
    if library_available():
        print(f"  Command library: {library_size()} commands (100% offline)")
    else:
        print("  Command library: not built  (run: python3 tools/build_library_tldr.py)")
    print()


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
            for line in sample_lines:
                print(f"      {line}ls")
        print(f"\n  {ui.GRAY}Use: theme <name>   or   vernux theme <name>{ui.RESET}\n")
        return current

    if target in THEMES:
        from modules.config import set_value
        set_value("theme", target)
        ui.print_success(f"Prompt theme set to '{target}'.", mode)
        return target

    ui.print_error(f"Unknown theme '{target}'. Choose: {', '.join(THEMES)}")
    return current


def handle_shell(args_str: str, mode: str):
    """Enable, disable, or inspect permanent Termux/Linux shell integration."""
    action = args_str.strip().lower()
    if action in ("enable", "on", "install"):
        updated = install_shell_integration()
        ui.print_success("Permanent VERNUX shell enabled.", mode)
        for path in updated:
            print(f"  {ui.GRAY}Hooked: {path}{ui.RESET}")
        print(f"  {ui.GRAY}Open a new session to launch straight into VERNUX (type 'exit' for raw shell).{ui.RESET}\n")
        return

    if action in ("disable", "off", "remove", "uninstall"):
        updated = remove_shell_integration()
        if os.path.exists(os.path.join(os.path.expanduser("~/.vernux"), "shell_disabled")):
            os.remove(os.path.join(os.path.expanduser("~/.vernux"), "shell_disabled"))
        ui.print_success("Permanent VERNUX shell disabled.", mode)
        for path in updated:
            print(f"  {ui.GRAY}Cleaned: {path}{ui.RESET}")
        print()
        return

    status = get_shell_status()
    state = f"{ui.GREEN}enabled{ui.RESET}" if status["enabled"] else f"{ui.GRAY}disabled{ui.RESET}"
    print(f"\n  {ui.BOLD}Permanent Shell:{ui.RESET} {state}")
    for path in status["targets"]:
        present = "active hook" if path in status["files"] else "not hooked"
        print(f"  {ui.GRAY}  {path} ({present}){ui.RESET}")
    print(f"\n  {ui.GRAY}Use: vernux shell enable   |   vernux shell disable{ui.RESET}\n")


def print_help(mode: str):
    """Print interactive help overview and command cheat sheet."""
    recipes = load_recipes()
    patterns = load_patterns()
    theme = config_get("theme", "vernux")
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
    for ex in [
        "files", "space", "open downloads", "make folder myapp",
        "go back", "open antigravity", "what is grep", "push my project to github",
    ]:
        print(f"  {ui.GRAY}>{ui.RESET}  {ex}")
    print()
    print(f"  {ui.BOLD}Recipes:{ui.RESET}")
    for rec in recipes[:5]:
        print(f"  {ui.CYAN}>{ui.RESET}  {rec['triggers'][0]}")
    print(f"  {ui.GRAY}  type 'recipes' for all {len(recipes)}{ui.RESET}")
    print()
    print(f"  {ui.BOLD}Commands:{ui.RESET}")
    for cmd, desc in [
        ("explain <cmd>", "explain any command, phrase, or 'explain last'"),
        ("learn mode / teach me", "show every real command + breakdown before running"),
        ("vernux doctor", "health check (20 checks)"),
        ("vernux update", "update VERNUX + offline data"),
        ("vernux stats", "session summary"),
        ("vernux config mode", "noob / learner / pro"),
        ("vernux theme [name]", "switch prompt theme (vernux/robby/power/minimal)"),
        ("vernux shell enable", "make VERNUX permanent in terminal on startup"),
        ("vernux recipes", "list all recipes"),
        ("vernux library <cmd>", "look up any command offline"),
        ("vernux library search <term>", "keyword search across library"),
        ("!<cmd> / ?<query>", "force raw shell command / force VERNUX lookup"),
        ("vernux --version", "show version"),
    ]:
        print(f"  {ui.CYAN}{cmd:<30}{ui.RESET} {ui.GRAY}{desc}{ui.RESET}")
    print()


def print_recipes_list():
    """Print available built-in multi-step recipes."""
    recipes = load_recipes()
    print(f"\n  {ui.BOLD}Built-in Recipes ({len(recipes)}):{ui.RESET}\n")
    for rec in recipes:
        print(f"  {ui.CYAN}▶{ui.RESET}  {rec['triggers'][0]:<42} {ui.GRAY}~{rec.get('estimated_minutes', '?')} min{ui.RESET}")
    print()


def handle_update(mode: str):
    """Run updater workflow and display concise status summary."""
    print(f"\n  {ui.CYAN}🔄 Checking for updates...{ui.RESET}\n")
    results = run_full_update(verbose=True)

    ver_info = results.get("version_check", {})
    code = results.get("code_update", {})
    pkg = results.get("pkg_cache", {})
    patterns = results.get("patterns", {})
    recipes = results.get("recipes", {})
    library = results.get("library", {})

    if ver_info.get("available"):
        if code.get("ok"):
            print(f"  {ui.GREEN}✔{ui.RESET}  Code updated → v{ver_info.get('latest_version', '?')}")
        else:
            print(f"  {ui.YELLOW}⚠{ui.RESET}  Code update failed: {code.get('message', 'unknown error')}")
    else:
        print(f"  {ui.GREEN}✔{ui.RESET}  Already up to date (v{ver_info.get('current_version', '?')})")

    for label, res in [
        ("Package cache", pkg), ("Patterns", patterns),
        ("Recipes", recipes), ("Command library", library),
    ]:
        if res and res.get("ok"):
            print(f"  {ui.GREEN}✔{ui.RESET}  {label} refreshed")
        elif res:
            print(f"  {ui.YELLOW}⚠{ui.RESET}  {label}: {res.get('message', 'skipped')}")

    print()
    if mode == "noob":
        print(f"  {ui.GRAY}VERNUX is ready to use.{ui.RESET}\n")
    else:
        print(f"  {ui.GRAY}Update complete.{ui.RESET}\n")
