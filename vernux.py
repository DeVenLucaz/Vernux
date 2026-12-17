# =============================================================================
# vernux.py — VERNUX Entry Point & CLI
# Version: 0.9.2 | Phase 8 — Pure Data Engine
# =============================================================================

from __future__ import annotations

import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules import PHASE_NAME, VERSION, ui
from modules.commands import (
    _extract_command_tokens,
    first_run_setup,
    handle_explain,
    handle_explain_last,
    handle_library,
    handle_shell,
    handle_stats,
    handle_theme,
    handle_update,
    library_auto_suggest,
    print_help,
    print_recipes_list,
    try_question_lookup,
)
from modules.config import get as config_get, load_config, set_value
from modules.context import get_session
from modules.device import detect_environment, load_profile
from modules.doctor import run_all_checks, run_quick_checks
from modules.executor import run, run_interactive
from modules.explainer import library_size
from modules.matcher import extract_params, load_patterns
from modules.pattern_runner import (
    _check_pattern_requires,
    _execute_matched_pattern,
    _prepare_pattern_command,
    _resolve_device_storage_paths,
    process_match,
)
from modules.recipes import load_recipes, match_recipe, run_recipe
from modules.shell_router import (
    _execute_native_command,
    _handle_builtin_cd,
    _handle_builtin_env,
    _resolve_executable,
    classify_shell_input,
)
from modules.theme import render_prompt, setup_readline

_NATURAL_MODE_MAP = {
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
_SWITCH_MODE_RE = re.compile(
    r"^(switch|change|use|set)\s+(?:to\s+)?(?:mode\s+)?(noob|learner|pro)(?:\s+mode)?$"
)


def _resolve_mode_switch(lower: str) -> str | None:
    """Return target mode ('noob'|'learner'|'pro') for explicit or natural switch phrases."""
    sw = _SWITCH_MODE_RE.match(lower)
    if sw:
        return sw.group(2)
    return _NATURAL_MODE_MAP.get(lower)


def handle_cli_args(args: list) -> bool:
    """Dispatch non-interactive CLI subcommands. Returns True if handled."""
    if not args:
        return False
    cmd = args[0].lower()

    if cmd == "doctor":
        ui.print_doctor_report(run_all_checks())
        return True
    if cmd == "quick-doctor":
        ui.print_doctor_report(run_quick_checks())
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
            print(f"\n  Mode      : {ui.BOLD}{cfg.get('mode', 'noob').upper()}{ui.RESET}")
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


def repl(mode: str):
    """Run VERNUX interactive prompt loop."""
    patterns = load_patterns()
    recipes = load_recipes()
    lib_cnt = library_size()
    theme = config_get("theme", "vernux")
    session = get_session()
    rl_on = sys.stdin.isatty() and setup_readline(session.get_cwd)

    lib_str = f", {lib_cnt} library cmds" if lib_cnt else ""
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

        ex_m = re.match(r"^explain\s+(.+)$", lower)
        if ex_m:
            handle_explain(ex_m.group(1), mode, session=session)
            continue

        new_mode = _resolve_mode_switch(lower)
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

        query = payload if route == "forced_ask" else user_input
        profile = load_profile()
        brand = profile.get("brand", "")
        recipe = match_recipe(query.lower())
        if recipe:
            run_recipe(recipe, mode, brand)
            continue

        process_match(query, mode)


def main():
    """CLI and interactive entry point."""
    args = sys.argv[1:]
    if handle_cli_args(args):
        return
    cfg = load_config()
    if cfg.get("first_run", True):
        first_run_setup()
        cfg = load_config()
    repl(cfg.get("mode", "noob"))


if __name__ == "__main__":
    main()
