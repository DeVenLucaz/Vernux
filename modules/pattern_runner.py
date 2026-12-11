# =============================================================================
# modules/pattern_runner.py — Pattern Preparation, Portability & Execution
# Version: 0.9.1 | Phase 8 — Pure Data Engine
# =============================================================================

import os
import re
import shlex
import shutil
import sys

from modules import ui
from modules.commands import library_auto_suggest, try_question_lookup
from modules.context import get_session
from modules.device import detect_environment, load_profile
from modules.executor import fill_params, resolve_new_cwd, run, run_interactive
from modules.matcher import load_patterns, match
from modules.mode import format_pre_run
from modules.notify import build_pre_task_notice
from modules.packages import (
    adapt_pkg_command,
    format_install_advice,
    get_install_advice,
    is_installed as pkg_is_installed,
)
from modules.reality_bridge import explain_scenario
from modules.recipes import suggest_recipes
from modules.safety import classify, requires_explicit_yes, requires_pattern_confirmation
from modules.shell_router import (
    _APP_LAUNCH_ALIASES,
    _INTERACTIVE_COMMANDS,
    _handle_builtin_cd,
    _resolve_executable,
)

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

_REQUIRE_BINARY_MAP = {
    "termux-api": "termux-battery-status",
    "iproute2": "ss",
    "openssh": "ssh",
    "nodejs": "node",
    "openjdk-21": "java",
    "mariadb": "mysqld",
}


def _apply_package_intelligence(user_input: str, command: str,
                                params: dict, mode: str) -> tuple[str, bool]:
    """Resolve package names cleanly, check RAM/install state, and return (cmd, proceed)."""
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
    ram_gb = profile.get("ram", {}).get("available_gb", 4.0)
    advice = get_install_advice(pkg, mode, ram_gb)

    if advice["unavailable"]:
        print(f"\n{format_install_advice(advice, mode)}\n")
        return command, False

    if advice["remapped"] and "pkg install" in command:
        command = advice["install_cmd"]

    msg = format_install_advice(advice, mode)
    if msg.strip():
        print(msg)
    elif advice["remapped"] and mode != "pro":
        print(f"  {ui.GRAY}(using '{advice['real_name']}' — resolved package name){ui.RESET}")

    if advice["installed"] and mode != "pro":
        if not ui.confirm("Install anyway?"):
            return command, False

    return command, True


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
    Validate placeholders, resolve current-folder self-references, ensure cp uses -r
    for folders, adapt Termux/desktop paths/tools, and shell-quote values with spaces.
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


def _check_pattern_requires(pattern: dict, mode: str) -> bool:
    """Ensure required system packages exist before running a matched command."""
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
    level = safety["level"]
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
    ui.print_result(
        exec_result["stdout"], exec_result["stderr"],
        exec_result["exit_code"], mode, exec_result["translated_error"],
        command=command,
    )
    if exec_result["exit_code"] == 0 and not exec_result["stdout"].strip():
        ui.print_success("Done.", mode)


def _prefer_directory_navigation(user_input: str, result: dict, cwd: str) -> dict:
    """Route 'open <folder>' to change_directory rather than open_file_nano when target isn't an existing file."""
    if not result.get("found") or result.get("pattern", {}).get("id") != "open_file_nano":
        return result
    low = user_input.strip().lower()
    if re.search(r"\b(file|nano|edit)\b", low):
        return result
    parts = user_input.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "open":
        return result
    target = parts[1].strip().strip("'\"")
    expanded = os.path.expanduser(target)
    resolved = expanded if os.path.isabs(expanded) else os.path.normpath(os.path.join(cwd, expanded))
    if not os.path.isfile(resolved):
        cd_pat = next((p for p in load_patterns() if p.get("id") == "change_directory"), None)
        if cd_pat:
            return {**result, "pattern": cd_pat, "params": {"path": target}}
    return result


def process_match(user_input: str, mode: str) -> None:
    """Match plain-English input against Reality Bridge, Q&A, patterns, library, and recipes."""
    session = get_session()
    profile = load_profile()
    brand = profile.get("brand", "")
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

    result = _prefer_directory_navigation(user_input, match(user_input), session.get_cwd())
    if not result["found"]:
        if try_question_lookup(user_input, mode):
            return
        if library_auto_suggest(user_input, mode):
            return
        if rb:
            return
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
