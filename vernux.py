# =============================================================================
# vernux.py — VERNUX Entry Point & CLI
# Version: 0.9.0 | Phase 8 — Pure Data Engine
# =============================================================================

import sys
import os
import re
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules                import VERSION, PHASE_NAME
from modules.config         import load_config, save_config, get as config_get, set_value
from modules.device         import load_profile, build_profile
from modules.matcher        import match, load_patterns
from modules.safety         import classify, requires_confirmation, requires_explicit_yes
from modules.executor       import run, resolve_new_cwd, fill_params
from modules.mode           import get_mode, get_description, format_pre_run, format_result
from modules.doctor         import run_all_checks, run_quick_checks
from modules.explainer      import explain, search_commands, library_available, library_size, list_categories, lookup as lib_lookup
from modules.packages       import resolve_name, get_install_advice, format_install_advice
from modules.reality_bridge import explain_scenario
from modules.context        import get_session
from modules.recipes        import match_recipe, suggest_recipes, run_recipe, load_recipes
from modules.notify         import build_pre_task_notice
from modules.updater        import run_full_update, check_for_update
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
def handle_explain(args_str: str, mode: str) -> bool:
    """
    Explain a command or search the offline knowledge base.
    Priority: COMMAND_DICT -> library.json -> close-match search.
    Returns True if a command explanation or search result was found.
    """
    cmd = args_str.strip()
    if not cmd:
        lib_count = library_size()
        hint = f" ({lib_count} commands in library)" if lib_count else ""
        print(f"\n  {ui.YELLOW}Usage: explain <command>{ui.RESET}{hint}\n")
        return False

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

    candidates = [topic, topic.split()[0]] + _extract_command_tokens(user_input)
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
            ui.print_did_you_mean(result["candidates"])
        else:
            tip = "try: explain <command>, library search <term>, or recipes"
            ui.print_info(f"I don't know how to do that yet. {tip}.")
        return
    pattern = result["pattern"]
    params  = result["params"]
    command = fill_params(pattern.get("command", ""), params)
    if "pkg install" in command or "pip install" in command:
        command, should_continue = _apply_package_intelligence(user_input, command, params, mode)
        if not should_continue:
            return
    safety = classify(command, session.to_safety_context())
    level  = safety["level"]
    if safety["hard_stop"]:
        ui.print_safety_warning("skull", safety["reason"])
        print(f"  {ui.RED}This command will not run.{ui.RESET}\n")
        return
    display = format_pre_run(pattern, mode, params)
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
    if requires_confirmation(level, mode):
        confirmed = ui.confirm("Run this?", require_yes=requires_explicit_yes(level))
        if not confirmed:
            ui.print_info("Cancelled.")
            return
    exec_result = run(command, cwd=session.get_cwd())
    if exec_result["exit_code"] == 0:
        new_cwd = resolve_new_cwd(command, session.get_cwd())
        session.update_cwd(new_cwd)
        if "pkg install" in command:
            parts = command.split()
            if len(parts) >= 3:
                session.track_installed(parts[2])
    session.log_command(user_input, command, exec_result["exit_code"])
    ui.print_result(exec_result["stdout"], exec_result["stderr"],
                    exec_result["exit_code"], mode, exec_result["translated_error"],
                    command=command)
    if exec_result["exit_code"] == 0 and not exec_result["stdout"].strip():
        ui.print_success("Done.", mode)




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
    print(f"  Mode           : {config_get('mode','noob').upper()}")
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
# Help
# ---------------------------------------------------------------------------
def print_help(mode: str):
    recipes  = load_recipes()
    patterns = load_patterns()
    print()
    print(f"{ui.BOLD}  VERNUX v{VERSION} — {mode.upper()} mode (100% offline data engine){ui.RESET}")
    lib_count = library_size()
    if lib_count:
        print(f"  {ui.GREEN}📚 Library: {lib_count} commands (Linux Command Library + tldr-pages){ui.RESET}")
    else:
        print(f"  {ui.GRAY}📚 Library: not built — run: python3 tools/build_library_tldr.py{ui.RESET}")
    print(f"  {ui.GRAY}{len(patterns)} patterns, {len(recipes)} recipes, zero external dependencies{ui.RESET}")
    print()
    print("  Say what you want to do:")
    for ex in ["install python", "what is grep", "check storage",
               "push my project to github", "compress folder"]:
        print(f"  {ui.GRAY}>{ui.RESET}  {ex}")
    print()
    print(f"  {ui.BOLD}Recipes:{ui.RESET}")
    for r in recipes[:5]:
        print(f"  {ui.CYAN}>{ui.RESET}  {r['triggers'][0]}")
    print(f"  {ui.GRAY}  type 'recipes' for all {len(recipes)}{ui.RESET}")
    print()
    print(f"  {ui.BOLD}Commands:{ui.RESET}")
    for cmd, desc in [
        ("vernux doctor",        "health check (20 checks)"),
        ("vernux update",        "update VERNUX + offline data"),
        ("vernux stats",         "session summary"),
        ("vernux explain <cmd>", "explain any command"),
        ("vernux config mode",   "noob / learner / pro"),
        ("vernux recipes",       "list all recipes"),
        ("vernux library <cmd>",       "look up any command offline"),
        ("vernux library search <term>","keyword search across library"),
        ("vernux library related <cmd>","find commands in same category"),
        ("vernux library categories",  "list all categories"),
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
            print(f"  Version   : v{VERSION} ({PHASE_NAME})")
            print(f"  Library   : {f'{lib_count} commands' if lib_count else 'not built'}")
            print(f"  First run : {cfg.get('first_run', False)}\n")
        return True

    if cmd == "explain":
        handle_explain(" ".join(args[1:]), config_get("mode", "learner"))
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
# REPL
# ---------------------------------------------------------------------------
def repl(mode: str):
    patterns = load_patterns()
    recipes  = load_recipes()
    lib_cnt  = library_size()
    lib_str  = f", {lib_cnt} library cmds" if lib_cnt else ""
    print(f"  {ui.GRAY}VERNUX v{VERSION} — {mode.upper()} — "
          f"{len(patterns)} patterns, {len(recipes)} recipes{lib_str} (offline). "
          f"'help' or 'exit'.{ui.RESET}\n")
    prompt = ui.get_prompt(mode)

    while True:
        try:
            user_input = input(prompt).strip()
        except (KeyboardInterrupt, EOFError):
            print(f"\n  {ui.GRAY}Goodbye.{ui.RESET}\n")
            break

        if not user_input:
            continue
        lower = user_input.lower()

        if lower in ("exit", "quit", "bye", "q"):
            session = get_session()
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
        if lower in ("library", "lib") or lower.startswith(("library ", "lib ")):
            args_part = lower.split(None, 1)[1].strip() if " " in lower else ""
            handle_library(args_part, mode)
            continue

        # Inline explain
        ex_m = (
            re.match(r"^explain\s+(.+)$", lower) or
            re.match(r"^what is\s+(.+)$", lower) or
            re.match(r"^what does\s+(\S+)", lower) or
            re.match(r"^how does\s+(\S+)", lower)
        )
        if ex_m:
            handle_explain(ex_m.group(1), mode)
            continue

        # Mode switch
        sw = re.match(r"^(switch|change)\s+mode\s+(noob|learner|pro)$", lower)
        if sw:
            mode = sw.group(2)
            set_value("mode", mode)
            prompt = ui.get_prompt(mode)
            ui.print_success(f"Switched to {mode.upper()} mode.", mode)
            continue

        # Recipe check (priority)
        profile = load_profile()
        brand   = profile.get("brand", "")
        recipe  = match_recipe(lower)
        if recipe:
            run_recipe(recipe, mode, brand)
            continue

        # Single pattern → offline knowledge fallback
        process_match(user_input, mode)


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
