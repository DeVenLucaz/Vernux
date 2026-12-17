"""
VERNUX Automated Test Suite (stdlib unittest — zero external dependencies).
Run: python3 -m unittest discover -s tests -v
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import vernux
from modules import PHASE, PHASE_NAME, VERSION, VERSION_INFO
from modules import commands, config, context, device, doctor, executor, explainer, matcher, mode, packages, pattern_runner, reality_bridge, recipes, safety, shell_router, theme, ui, updater
from tools import build_db


class PureDataBaselineTests(unittest.TestCase):
    """Ensure AI removal is complete and core metadata/data integrity holds."""

    def test_no_ai_files_or_runtime_references(self):
        self.assertFalse((ROOT / "modules" / "interpreter.py").exists())
        self.assertFalse((ROOT / "models.json").exists())
        self.assertEqual(VERSION, "0.9.2")
        self.assertEqual(VERSION_INFO, (0, 9, 2))
        self.assertEqual(PHASE, 8)
        self.assertEqual(PHASE_NAME, "PURE DATA ENGINE")

        runtime_files = [ROOT / "vernux.py", ROOT / "install.sh"] + list((ROOT / "modules").glob("*.py"))
        forbidden = ("modules.interpreter", "models.json", "ai-setup", "install-model", "llama-cli")
        for fpath in runtime_files:
            content = fpath.read_text(encoding="utf-8")
            for needle in forbidden:
                self.assertNotIn(needle, content, f"Unexpected AI reference {needle!r} in {fpath}")

    def test_data_files_valid_and_populated(self):
        patterns = matcher.load_patterns(force_reload=True)
        self.assertGreaterEqual(len(patterns), 150)
        seen_ids = set()
        for entry in patterns:
            ok, errs = build_db.validate_entry(entry)
            self.assertTrue(ok, f"Invalid pattern {entry.get('id')}: {errs}")
            pid = entry["id"]
            self.assertNotIn(pid, seen_ids, f"Duplicate pattern id: {pid}")
            seen_ids.add(pid)

        loaded_recipes = recipes.load_recipes(force_reload=True)
        self.assertGreaterEqual(len(loaded_recipes), 10)
        for rec in loaded_recipes:
            self.assertTrue(rec.get("id"))
            self.assertTrue(rec.get("triggers"))
            self.assertTrue(rec.get("steps"))

        pkg_data = json.loads((ROOT / "data" / "pkg_cache.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(pkg_data.get("packages", [])), 50)

        rb_files = list((ROOT / "data" / "universal" / "reality_bridge").glob("*.json"))
        self.assertGreaterEqual(len(rb_files), 3)
        for rbf in rb_files:
            parsed = json.loads(rbf.read_text(encoding="utf-8"))
            self.assertIsInstance(parsed, dict)
            self.assertGreater(len(parsed), 0)

    def test_config_strips_deprecated_ai_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(json.dumps({
                "mode": "learner",
                "first_run": False,
                "llm_enabled": True,
                "llm_model": "old.gguf",
            }))
            with mock.patch.object(config, "CONFIG_DIR", tmp), \
                 mock.patch.object(config, "CONFIG_FILE", str(cfg_path)):
                loaded = config.load_config()
            self.assertEqual(loaded["mode"], "learner")
            self.assertNotIn("llm_enabled", loaded)
            self.assertNotIn("llm_model", loaded)
            self.assertNotIn("llm_enabled", config.DEFAULTS)


class MatcherAndParamsTests(unittest.TestCase):
    """Test pure-data pattern matching, synonym normalization, and parameter extraction."""

    def test_exact_and_synonym_pattern_matching(self):
        cases = [
            ("install python", "install_python"),
            ("check storage", "check_storage"),
            ("how much disk space left", "check_storage"),
            ("create new directory myapp", "make_folder"),
            ("delete oldfile.txt", "delete_file"),
        ]
        for query, expected_id in cases:
            res = matcher.match(query)
            self.assertTrue(res["found"], f"Expected match for {query!r}")
            self.assertEqual(res["pattern"]["id"], expected_id, f"Unexpected match for {query!r}")

    def test_generic_package_slot_and_hyphen_preservation(self):
        res = matcher.match("install yt-dlp")
        self.assertTrue(res["found"])
        self.assertEqual(res["pattern"]["id"], "install_package")
        self.assertEqual(res["params"].get("package"), "yt-dlp")

    def test_filename_path_url_and_suffix_dedup(self):
        make_folder_pat = next(p for p in matcher.load_patterns() if p["id"] == "make_folder")
        params = matcher.extract_params("create a folder called myproject", make_folder_pat)
        self.assertEqual(params["folder_name"], "myproject")

        del_pat = next(p for p in matcher.load_patterns() if p["id"] == "delete_file")
        params2 = matcher.extract_params("delete file notes.txt", del_pat)
        self.assertEqual(params2["filename"], "notes.txt")

        unzip_pat = next(p for p in matcher.load_patterns() if p["id"] == "unzip_file")
        params3 = matcher.extract_params("unzip archive.zip", unzip_pat)
        self.assertEqual(params3["file"], "archive")

        clone_pat = next(p for p in matcher.load_patterns() if p["id"] == "clone_repo")
        params4 = matcher.extract_params("clone repo https://github.com/DeVenLucaz/Vernux.git", clone_pat)
        self.assertEqual(params4["url"], "https://github.com/DeVenLucaz/Vernux.git")

    def test_questions_do_not_hijack_execution_patterns(self):
        res = matcher.match("what does grep do")
        # Stop-word filtering removes 'what'/'does' so 'grep' alone won't falsely execute a destructive command
        if res["found"]:
            self.assertNotEqual(res["pattern"]["safety"], "red")


class RecipesSafetyAndKnowledgeTests(unittest.TestCase):
    """Test recipe matching, safety checks, package resolution, and offline explainers."""

    def test_recipe_exact_and_fuzzy_match(self):
        rec1 = recipes.match_recipe("push project to github")
        self.assertIsNotNone(rec1)
        self.assertEqual(rec1["id"], "push_project_to_github")

        rec2 = recipes.match_recipe("help me backup termux into sdcard")
        self.assertIsNotNone(rec2)
        self.assertEqual(rec2["id"], "backup_termux")

        # Token-overlap match when extra words sit between trigger words
        rec3 = recipes.match_recipe("please backup my termux")
        self.assertIsNotNone(rec3)
        self.assertEqual(rec3["id"], "backup_termux")

        # 2/3 overlap ("youtube", "video") resolves directly; partial "youtube music" suggests it
        self.assertEqual(recipes.match_recipe("youtube video")["id"], "download_youtube_video")
        hints = recipes.suggest_recipes("youtube music")
        self.assertTrue(any(r["id"] == "download_youtube_video" for r in hints))

    def test_safety_and_confirmation_matrix(self):
        self.assertTrue(safety.classify("rm -rf /")["hard_stop"])
        self.assertTrue(safety.classify(":(){ :|:& };:")["hard_stop"])
        self.assertEqual(safety.classify("rm -rf /sdcard/Download/foo")["level"], "skull")
        self.assertEqual(safety.classify("rm -rf ./build")["level"], "yellow")
        self.assertEqual(safety.classify("ls -la")["level"], "green")

        # Regression check for swapped (mode, level) bug in vernux.py
        self.assertTrue(safety.requires_confirmation("green", "noob"))
        self.assertFalse(safety.requires_confirmation("green", "learner"))
        self.assertTrue(safety.requires_confirmation("yellow", "learner"))
        self.assertFalse(safety.requires_confirmation("yellow", "pro"))
        self.assertTrue(safety.requires_confirmation("red", "pro"))
        self.assertTrue(safety.requires_explicit_yes("skull"))

    def test_package_resolution(self):
        with mock.patch.object(packages, "detect_pkg_manager", return_value="pkg"):
            self.assertEqual(packages.resolve_name("python"), ("python3", True))
            self.assertEqual(packages.resolve_name("gcc"), ("clang", True))
            self.assertEqual(packages.resolve_name("youtube-dl"), ("yt-dlp", True))
            self.assertEqual(packages.resolve_name("code"), (None, False))
        with mock.patch.object(packages, "detect_pkg_manager", return_value="apt"):
            self.assertEqual(packages.resolve_name("python"), ("python3", True))
            self.assertEqual(packages.resolve_name("gcc"), ("gcc", False))

    def test_reality_bridge_built_in_and_json(self):
        scen1 = reality_bridge.match_scenario("permission denied sdcard")
        self.assertIsNotNone(scen1)
        self.assertEqual(scen1["category"], "storage")

        scen2 = reality_bridge.match_scenario("git push rejected")
        self.assertIsNotNone(scen2)
        self.assertIn("pull", reality_bridge.get_response(scen2, "learner").lower())

    def test_explainer_dict_and_library_file(self):
        self.assertIn("grep", explainer.lookup("grep")["synopsis"])
        self.assertIn("Ctrl+F", explainer.explain("grep", "noob"))

        with tempfile.TemporaryDirectory() as tmp:
            lib_file = Path(tmp) / "library.json"
            lib_file.write_text(json.dumps({
                "commands": {
                    "ripgrep": {
                        "name": "ripgrep",
                        "synopsis": "rg [options] pattern [path]",
                        "description": "Fast recursive line-oriented search tool.",
                        "short": "Fast text search tool written in Rust.",
                        "examples": ["rg TODO ."],
                        "category": "text",
                    }
                }
            }))
            with mock.patch.object(explainer, "_LIBRARY_FILE", str(lib_file)), \
                 mock.patch.object(explainer, "_LIBRARY_DATA", None), \
                 mock.patch.object(explainer, "_LIBRARY_LOADED", False):
                self.assertTrue(explainer.library_available())
                self.assertEqual(explainer.library_size(), 1)
                out = explainer.explain("ripgrep", "learner")
                self.assertIn("Fast recursive line-oriented search tool", out)
            explainer._LIBRARY_DATA = None
            explainer._LIBRARY_LOADED = False


class CLIDoctorAndUpdaterTests(unittest.TestCase):
    """Test CLI commands, doctor report shape, updater helpers, and package remap flow."""

    def test_cli_version_help_recipes(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            handled = vernux.handle_cli_args(["--version"])
        self.assertTrue(handled)
        self.assertIn(VERSION, buf.getvalue())
        self.assertIn("PURE DATA ENGINE", buf.getvalue())

        buf = io.StringIO()
        with redirect_stdout(buf):
            handled = vernux.handle_cli_args(["help"])
        self.assertTrue(handled)
        text = buf.getvalue()
        self.assertIn("offline", text.lower())
        self.assertNotIn("ai-setup", text)
        self.assertNotIn("install-model", text)

    def test_doctor_checks_count_and_no_ai(self):
        with mock.patch.object(doctor, "_run", return_value=("", 1)), \
             mock.patch("shutil.which", return_value=None):
            checks = doctor.run_all_checks()
            quick = doctor.run_quick_checks()
        self.assertEqual(len(checks), 20)
        self.assertEqual(len(quick), 6)
        names = [c["name"] for c in checks]
        self.assertNotIn("models.json", names)
        self.assertNotIn("llama.cpp", names)
        self.assertNotIn("Local AI model", names)

        data_chk = doctor.check_vernux_data()
        self.assertEqual(data_chk["status"], "ok")

    def test_process_match_remaps_package_and_uses_correct_confirm_args(self):
        fake_profile = {"brand": "generic", "ram": {"available_gb": 4.0}, "tier": "low-mid"}
        with mock.patch.object(pattern_runner, "load_profile", return_value=fake_profile), \
             mock.patch.object(packages, "detect_pkg_manager", return_value="pkg"), \
             mock.patch.object(packages, "is_installed", return_value=False), \
             mock.patch.object(ui, "confirm", return_value=True) as mock_confirm, \
             mock.patch.object(pattern_runner, "run", return_value={
                 "stdout": "", "stderr": "", "exit_code": 0, "translated_error": "", "timed_out": False
             }) as mock_run:
            buf = io.StringIO()
            with redirect_stdout(buf):
                vernux.process_match("install gcc", "noob")
            mock_confirm.assert_called_once()
            mock_run.assert_called_once()
            called_cmd = mock_run.call_args[0][0]
            self.assertEqual(called_cmd, "pkg install clang -y")

    def test_process_match_question_answers_offline(self):
        fake_profile = {"brand": "generic", "ram": {"available_gb": 4.0}, "tier": "low-mid"}
        with mock.patch.object(pattern_runner, "load_profile", return_value=fake_profile):
            buf = io.StringIO()
            with redirect_stdout(buf):
                vernux.process_match("how to use grep", "learner")
        out = buf.getvalue()
        self.assertIn("GREP", out)
        self.assertNotIn("ai-setup", out)

        # Action-style questions like checking storage still resolve to commands
        with mock.patch.object(pattern_runner, "load_profile", return_value=fake_profile), \
             mock.patch.object(ui, "confirm", return_value=True), \
             mock.patch.object(pattern_runner, "run", return_value={
                 "stdout": "", "stderr": "", "exit_code": 0, "translated_error": "", "timed_out": False
             }) as mock_run:
            with redirect_stdout(io.StringIO()):
                vernux.process_match("how do i check storage", "noob")
            self.assertEqual(mock_run.call_args[0][0], "df -h ~")

    def test_updater_version_and_ref_pinning(self):
        self.assertTrue(updater.compare_versions("0.8.0", "0.9.0"))
        self.assertTrue(updater.compare_versions("0.9.1", "0.9.2"))
        self.assertFalse(updater.compare_versions("0.9.2", "0.9.2"))
        self.assertEqual(updater._resolve_raw_base("v0.9.0"), "https://raw.githubusercontent.com/DeVenLucaz/Vernux/v0.9.0")
        self.assertEqual(updater._resolve_raw_base(""), "https://raw.githubusercontent.com/DeVenLucaz/Vernux/main")

    def test_build_db_merge_preserves_rich_dataset(self):
        existing = [{"id": "a", "triggers": ["a"], "command": "echo a", "safety": "green", "requires": []}]
        seeds = [
            {"id": "a", "triggers": ["old"], "command": "old", "safety": "green", "requires": []},
            {"id": "b", "triggers": ["b"], "command": "echo b", "safety": "green", "requires": []},
        ]
        merged = build_db._merge_by_key(existing, seeds, "id")
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["command"], "echo a")


class ThemeAndShellIntegrationTests(unittest.TestCase):
    """Test Oh-My-Zsh-style themes, shell passthrough routing, and startup hooks."""

    def test_render_all_themes_and_readline_wrapping(self):
        for name in theme.THEMES:
            prompt = theme.render_prompt(
                mode="noob",
                theme=name,
                cwd=str(ROOT),
                last_exit=1,
                for_readline=True,
            )
            self.assertIn("\001", prompt)
            self.assertIn("\002", prompt)
            self.assertTrue(len(prompt) > 0)

        vernux_prompt = theme.render_prompt(mode="learner", theme="vernux", cwd=str(ROOT), last_exit=0)
        self.assertIn("VERNUX", vernux_prompt)
        expected_dir = "~" if ROOT == Path.home() else ROOT.name
        self.assertIn(expected_dir, vernux_prompt)

    def test_shell_integration_install_idempotent_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc = Path(tmp) / ".zshrc"
            rc.write_text('export ZSH="$HOME/.oh-my-zsh"\nZSH_THEME="robbyrussell"\n')
            disabled = Path(tmp) / "shell_disabled"
            disabled.write_text("1")

            with mock.patch.object(theme, "DISABLED_FLAG", str(disabled)):
                updated = theme.install_shell_integration(rc_files=[str(rc)], vernux_entry="/opt/vernux/vernux.py")
                self.assertEqual(updated, [str(rc)])
                content = rc.read_text()
                self.assertIn('ZSH_THEME="robbyrussell"', content)
                self.assertIn(theme.START_MARKER, content)
                self.assertIn("VERNUX_ACTIVE", content)
                self.assertFalse(disabled.exists())

                # Re-running install replaces rather than duplicating hook block
                theme.install_shell_integration(rc_files=[str(rc)], vernux_entry="/opt/vernux/vernux.py")
                content2 = rc.read_text()
                self.assertEqual(content2.count(theme.START_MARKER), 1)

                status = theme.get_shell_status(rc_files=[str(rc)])
                self.assertTrue(status["enabled"])

                removed = theme.remove_shell_integration(rc_files=[str(rc)])
                self.assertEqual(removed, [str(rc)])
                content3 = rc.read_text()
                self.assertNotIn(theme.START_MARKER, content3)
                self.assertIn('ZSH_THEME="robbyrussell"', content3)

    def test_classify_shell_input_native_vs_natural_language(self):
        native_cases = [
            ("!ls -la", "forced_shell"),
            ("cd Vernux", "builtin_cd"),
            ("export FOO=bar", "builtin_env"),
            ("ls -la", "native_shell"),
            ("git diff", "native_shell"),
            ("python3 -V", "native_shell"),
            ("echo hi | grep hi", "native_shell"),
            ("./install.sh", "native_shell"),
        ]
        for raw, expected in native_cases:
            route, _ = vernux.classify_shell_input(raw)
            self.assertEqual(route, expected, f"Expected {expected} for {raw!r}, got {route!r}")

        vernux_cases = [
            "? check storage",
            "install python",
            "make folder myapp",
            "find large files",
            "why is my storage full",
            "how to use grep",
        ]
        for raw in vernux_cases:
            route, _ = vernux.classify_shell_input(raw)
            self.assertIn(route, ("vernux", "forced_ask"), f"Expected Vernux route for {raw!r}, got {route!r}")

    def test_native_execution_enforces_safety_and_cd_env(self):
        sess = context.SessionContext()
        orig_cwd = os.getcwd()
        try:
            with mock.patch.object(shell_router, "run_interactive") as mock_ri:
                with redirect_stdout(io.StringIO()):
                    code = vernux._execute_native_command("rm -rf /", "pro", sess)
                self.assertEqual(code, 1)
                mock_ri.assert_not_called()

            with mock.patch.object(shell_router, "run_interactive", return_value=0) as mock_ri:
                code = vernux._execute_native_command("echo hello", "noob", sess)
                self.assertEqual(code, 0)
                mock_ri.assert_called_once()
                self.assertEqual(sess.last_exit_code, 0)

            with tempfile.TemporaryDirectory() as tmp:
                rc = vernux._handle_builtin_cd(tmp, sess)
                self.assertEqual(rc, 0)
                self.assertEqual(os.path.realpath(sess.get_cwd()), os.path.realpath(tmp))

            rc_env = vernux._handle_builtin_env("export VERNUX_TEST_VAR=pure_data", sess)
            self.assertEqual(rc_env, 0)
            self.assertEqual(os.environ.get("VERNUX_TEST_VAR"), "pure_data")
            vernux._handle_builtin_env("unset VERNUX_TEST_VAR", sess)
            self.assertNotIn("VERNUX_TEST_VAR", os.environ)
        finally:
            os.chdir(orig_cwd)

    def test_folder_copy_to_phone_and_storage_ui_formatting(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(pattern_runner, "detect_environment", return_value="termux"), \
             mock.patch.object(os.path, "isdir", side_effect=lambda p: p == "/sdcard/Download" or str(p).startswith(tmp)):
            llamdrop_dir = Path(tmp) / "llamdrop"
            llamdrop_dir.mkdir()
            backup_dir = Path(tmp) / "backup"

            # 1. From parent directory: 'save llamdrop folder to phone' -> cp -r llamdrop /sdcard/Download/
            res = matcher.match("save llamdrop folder to phone")
            self.assertTrue(res["found"])
            self.assertEqual(res["pattern"]["id"], "copy_to_downloads")
            cmd, _, err = vernux._prepare_pattern_command("save llamdrop folder to phone", res["pattern"], res["params"], tmp)
            self.assertIsNone(err)
            self.assertEqual(cmd, "cp -r llamdrop /sdcard/Download/")

            # 2. Already inside ~/llamdrop: resolves self-reference to full folder path
            cmd_inside, _, err_inside = vernux._prepare_pattern_command(
                "save llamdrop folder to phone", res["pattern"], res["params"], str(llamdrop_dir)
            )
            self.assertIsNone(err_inside)
            self.assertEqual(cmd_inside, f"cp -r {llamdrop_dir} /sdcard/Download/")

            # 3. 'save this folder to phone' resolves to current directory
            res_this = matcher.match("save this folder to phone")
            self.assertTrue(res_this["found"])
            cmd_this, _, err_this = vernux._prepare_pattern_command(
                "save this folder to phone", res_this["pattern"], res_this["params"], str(llamdrop_dir)
            )
            self.assertIsNone(err_this)
            self.assertEqual(cmd_this, f"cp -r {llamdrop_dir} /sdcard/Download/")

            # 4. Missing target name fails gracefully instead of passing '<file>' to bash
            res_empty = matcher.match("save to phone")
            self.assertTrue(res_empty["found"])
            _, _, err_empty = vernux._prepare_pattern_command("save to phone", res_empty["pattern"], res_empty["params"], tmp)
            self.assertIsNotNone(err_empty)

            # 5. 'copy myfolder to backup' matches copy_file and adds -r for folders
            myfolder = Path(tmp) / "myfolder"
            myfolder.mkdir()
            res_cp = matcher.match("copy myfolder to backup")
            self.assertTrue(res_cp["found"])
            self.assertEqual(res_cp["pattern"]["id"], "copy_file")
            cmd_cp, _, err_cp = vernux._prepare_pattern_command("copy myfolder to backup", res_cp["pattern"], res_cp["params"], tmp)
            self.assertIsNone(err_cp)
            self.assertEqual(cmd_cp, "cp -r myfolder backup")
            self.assertFalse(backup_dir.exists())

            # 6. Exact and typo'd 'copy ... to downloads/dowmloads' beats copy_file
            for phrase in (
                "copy llamdrop to downloads",
                "copy llamdrop to dowmloads",
                "copy to dowmloads llamdrop",
                "copy llamdrop folder to dowmloads",
            ):
                r_dl = matcher.match(phrase)
                self.assertTrue(r_dl["found"], f"Expected match for {phrase!r}")
                self.assertEqual(r_dl["pattern"]["id"], "copy_to_downloads", f"Wrong pattern for {phrase!r}")
                self.assertEqual(r_dl["params"].get("file"), "llamdrop", f"Wrong file param for {phrase!r}")
                c_dl, _, e_dl = vernux._prepare_pattern_command(phrase, r_dl["pattern"], r_dl["params"], tmp)
                self.assertIsNone(e_dl)
                self.assertEqual(c_dl, "cp -r llamdrop /sdcard/Download/")

        # 6. Storage unit formatting: df -h '15G' -> '15GB' (not '15GK') and raw KB -> GB
        df_h_out = "Filesystem Size Used Avail Use% Mounted on\n/dev/block/dm-48 108G 92G 15G 87% /data/user/0\n"
        self.assertEqual(ui._translate_stdout_noob(df_h_out, "df -h ~").strip(), "Storage: 87% used. About 15GB free.")
        df_kb_out = "Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/block/dm-48 112744416 96935548 15587060 87% /data/user/0\n"
        self.assertEqual(ui._translate_stdout_noob(df_kb_out, "df ~").strip(), "Storage: 87% used. About 14.9GB free.")

        # 7. Error map translates cp directory omission error cleanly
        self.assertIn("-r", executor.translate_error("cp: -r not specified; omitting directory 'llamdrop'"))

    def test_open_antigravity_and_shadowed_executable_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_bin = Path(tmp) / "bad_bin"
            good_bin = Path(tmp) / "good_bin"
            work_dir = Path(tmp) / "work"
            sub_dir = work_dir / "myproj"
            sample_file = work_dir / "notes.txt"
            bad_bin.mkdir()
            good_bin.mkdir()
            sub_dir.mkdir(parents=True)
            sample_file.write_text("hello\n")

            bad_agy = bad_bin / "agy"
            bad_agy.write_text("#!/nonexistent/interp/ld-linux\necho bad\n")
            bad_agy.chmod(0o755)

            good_agy = good_bin / "agy"
            good_agy.write_text("#!/bin/sh\necho ok\n")
            good_agy.chmod(0o755)

            good_nano = good_bin / "nano"
            good_nano.write_text("#!/bin/sh\necho nano\n")
            good_nano.chmod(0o755)

            fake_path = f"{bad_bin}{os.pathsep}{good_bin}"
            with mock.patch.dict(os.environ, {"PATH": fake_path, "EDITOR": "nano"}):
                # 1. Skips shadowed broken binary and finds runnable agy in PATH
                self.assertEqual(vernux._resolve_executable("agy"), str(good_agy))

                # 2. 'open antigravity' / 'antigravity' / 'agy' all route to native runnable agy
                for phrase in ("open antigravity", "launch antigravity", "start antigravity", "antigravity", "open agy", "agy"):
                    route, payload = vernux.classify_shell_input(phrase, cwd=str(work_dir))
                    self.assertEqual(route, "native_shell", f"Expected native_shell for {phrase!r}")
                    self.assertEqual(payload, str(good_agy), f"Unexpected payload for {phrase!r}")

                route_args, payload_args = vernux.classify_shell_input("open antigravity --continue", cwd=str(work_dir))
                self.assertEqual(route_args, "native_shell")
                self.assertEqual(payload_args, f"{good_agy} --continue")

                # 3. 'open <existing_folder>' stays Vernux cd; 'open <existing_file>' opens editor
                route_dir, _ = vernux.classify_shell_input("open myproj", cwd=str(work_dir))
                self.assertEqual(route_dir, "vernux")
                route_file, payload_file = vernux.classify_shell_input("open notes.txt", cwd=str(work_dir))
                self.assertEqual(route_file, "native_shell")
                self.assertEqual(payload_file, "nano notes.txt")

            # 4. When agy is missing on PATH, 'open antigravity' fails cleanly instead of cd antigravity
            with mock.patch.dict(os.environ, {"PATH": str(work_dir)}):
                cd_pat = next(p for p in matcher.load_patterns() if p["id"] == "change_directory")
                _, _, err_app = vernux._prepare_pattern_command(
                    "open antigravity", cd_pat, {"path": "antigravity"}, str(work_dir)
                )
                self.assertIsNotNone(err_app)
                self.assertIn("agy", err_app)

                _, _, err_file = vernux._prepare_pattern_command(
                    "open notes.txt", cd_pat, {"path": "notes.txt"}, str(work_dir)
                )
                self.assertIsNotNone(err_file)
                self.assertIn("file", err_file.lower())

    def test_beginner_mobile_phrases_readonly_and_interactive_ux(self):
        # 1. Natural everyday beginner phrases match the right commands
        expected = [
            ("files", "list_files"),
            ("show my files", "list_files"),
            ("whats in here", "list_files"),
            ("make folder", "make_folder"),
            ("make folder myapp", "make_folder"),
            ("new folder myapp", "make_folder"),
            ("find hello in files", "search_in_files"),
            ("space", "check_storage"),
            ("ram", "check_ram"),
            ("battery", "termux_battery_status"),
            ("my ip", "show_ip_address"),
            ("wifi", "check_internet"),
            ("go back", "go_back"),
            ("back", "go_back"),
            ("home", "go_home"),
            ("open downloads", "open_downloads"),
            ("downloads", "open_downloads"),
            ("open camera", "open_camera"),
            ("open phone storage", "open_sdcard"),
            ("save my work", "git_commit"),
            ("find large files", "show_big_files"),
        ]
        for query, pid in expected:
            res = matcher.match(query)
            self.assertTrue(res["found"], f"Expected match for {query!r}")
            self.assertEqual(res["pattern"]["id"], pid, f"Wrong pattern for {query!r}")

        # 2. Synonym action verbs (del) do not leak into filename extraction
        del_res = matcher.match("del notes.txt")
        self.assertTrue(del_res["found"])
        self.assertEqual(del_res["pattern"]["id"], "delete_file")
        self.assertEqual(del_res["params"].get("filename"), "notes.txt")

        # 3. Weak stray-word overlaps don't misfire unrelated commands or zero-hit wildcard slots
        self.assertFalse(matcher.match("clean junk")["found"])
        self.assertFalse(matcher.match("close app")["found"])
        self.assertNotIn("copy_file", [c["id"] for c in matcher.match("clean junk")["candidates"]])

        # 4. Read-only fast-path skips [y/N] in noob mode while mutations still confirm
        for cmd in ("ls -la", "df -h ~", "free -h", "ip addr show | grep 'inet '", "git status", "cd /sdcard/Download"):
            self.assertTrue(safety.is_read_only_command(cmd), f"Expected read-only: {cmd!r}")
            self.assertFalse(safety.requires_pattern_confirmation("green", "noob", cmd))
        for cmd in ("mkdir -p app", "rm notes.txt", "pkg install python3 -y", "git push", "echo hi > out.txt", "tail -f log.txt"):
            self.assertFalse(safety.is_read_only_command(cmd), f"Expected non-read-only: {cmd!r}")
            self.assertTrue(safety.requires_pattern_confirmation("green", "noob", cmd))

        # 5. 'what is my ip' runs show_ip_address while 'what is grep' explains grep
        fake_profile = {"brand": "generic", "ram": {"available_gb": 4.0}, "tier": "low-mid"}
        with mock.patch.object(pattern_runner, "load_profile", return_value=fake_profile), \
             mock.patch.object(vernux.shutil, "which", return_value="/usr/bin/ifconfig"), \
             mock.patch.object(pattern_runner, "run", return_value={
                 "stdout": "        inet 192.168.1.5  netmask 255.255.255.0\n", "stderr": "", "exit_code": 0, "translated_error": "", "timed_out": False
             }) as mock_run:
            buf_ip = io.StringIO()
            with redirect_stdout(buf_ip):
                vernux.process_match("what is my ip", "noob")
            self.assertEqual(mock_run.call_args[0][0], "ifconfig | grep 'inet '")
            self.assertIn("192.168.1.5", buf_ip.getvalue())

        with mock.patch.object(pattern_runner, "load_profile", return_value=fake_profile), \
             mock.patch.object(pattern_runner, "run") as mock_run_grep:
            buf = io.StringIO()
            with redirect_stdout(buf):
                vernux.process_match("what is grep", "noob")
            mock_run_grep.assert_not_called()
            self.assertIn("GREP", buf.getvalue())

        # 6. Interactive missing-param prompt fills '<folder_name>' when user enters 'demo'
        with mock.patch.object(pattern_runner, "load_profile", return_value=fake_profile), \
             mock.patch("builtins.input", return_value="demo"), \
             mock.patch.object(ui, "confirm", return_value=True), \
             mock.patch.object(pattern_runner, "run", return_value={
                 "stdout": "", "stderr": "", "exit_code": 0, "translated_error": "", "timed_out": False
             }) as mock_run_mk:
            with redirect_stdout(io.StringIO()):
                vernux.process_match("make folder", "noob")
            self.assertEqual(mock_run_mk.call_args[0][0], "mkdir -p demo")

        # 7. 'Did you mean?' stores candidates and '1' in REPL runs candidate #1
        sess = context.SessionContext()
        with mock.patch.object(pattern_runner, "get_session", return_value=sess), \
             mock.patch.object(pattern_runner, "load_profile", return_value=fake_profile), \
             mock.patch.object(pattern_runner, "library_auto_suggest", return_value=False):
            buf_dym = io.StringIO()
            with redirect_stdout(buf_dym):
                vernux.process_match("clean junk", "noob")
            self.assertTrue(len(sess.last_candidates) >= 1)
            self.assertIn("Tap 1, 2, or 3", buf_dym.getvalue())

        # 8. update_cwd tracks _prev_cwd so 'go back' (cd -) returns from any folder change
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            sess_nav = context.SessionContext()
            orig_dir = os.getcwd()
            try:
                sess_nav.update_cwd(tmp1)
                sess_nav.update_cwd(tmp2)
                with redirect_stdout(io.StringIO()):
                    rc_back = vernux._handle_builtin_cd("-", sess_nav)
                self.assertEqual(rc_back, 0)
                self.assertEqual(os.path.realpath(sess_nav.get_cwd()), os.path.realpath(tmp1))
            finally:
                os.chdir(orig_dir)


class AuditAndNoobLearningTests(unittest.TestCase):
    """Verify Termux audit fixes, matcher index scaling, and noob learning UX."""

    def test_patterns_deduplicated_and_termux_safe(self):
        raw = json.loads((ROOT / "data" / "patterns.json").read_text(encoding="utf-8"))
        patterns = raw.get("patterns", raw)
        self.assertGreaterEqual(len(patterns), 150)

        seen_triggers = {}
        collisions = []
        by_id = {}
        for p in patterns:
            by_id[p["id"]] = p
            for trig in p.get("triggers", []):
                norm = " ".join(trig.lower().split())
                if norm in seen_triggers and seen_triggers[norm] != p["id"]:
                    collisions.append((norm, seen_triggers[norm], p["id"]))
                seen_triggers[norm] = p["id"]

        self.assertEqual(collisions, [])
        self.assertIn("ifconfig", by_id["show_ip_address"]["command"])
        self.assertIn("ifconfig", by_id["show_network_interfaces"]["command"])
        self.assertEqual(by_id["check_command_exists"]["command"], "command -v {command}")
        self.assertIn("iproute2", by_id["check_open_ports"].get("requires", []))

    def test_matcher_index_handles_exact_short_fuzzy_and_scaled_sets(self):
        patterns = matcher.load_patterns()
        self.assertEqual(matcher.match("files")["pattern"]["id"], "list_files")
        self.assertEqual(matcher.match("ls")["pattern"]["id"], "list_files")
        self.assertEqual(matcher.match("instal python")["pattern"]["id"], "install_python")
        self.assertFalse(matcher.match("zqxwvut nothing here")["found"])

        # Simulate scaling past 700 patterns and verify target resolution remains exact
        scaled = list(patterns)
        for round_idx in range(4):
            for idx, p in enumerate(patterns):
                copy_p = dict(p)
                copy_p["id"] = f"scaled_{round_idx}_{p['id']}"
                copy_p["triggers"] = [f"extra{round_idx}{idx} {t}" for t in p.get("triggers", [])[:1]]
                scaled.append(copy_p)
        with mock.patch.object(matcher, "load_patterns", return_value=scaled):
            res = matcher.match("check disk space")
        self.assertTrue(res["found"])
        self.assertEqual(res["pattern"]["id"], "check_storage")

    def test_ifconfig_fallback_and_requires_precheck(self):
        pat_ip = {"id": "show_ip_address", "command": "ifconfig | grep 'inet '"}
        with mock.patch.object(vernux.shutil, "which", side_effect=lambda b: None if b == "ifconfig" else "/usr/bin/ip"):
            prepared, _, err = vernux._prepare_pattern_command("what is my ip", pat_ip, {}, os.getcwd())
        self.assertIsNone(err)
        self.assertEqual(prepared, "ip addr show | grep 'inet '")

        pat_ports = {"id": "check_open_ports", "requires": ["iproute2"]}
        with mock.patch.object(vernux.shutil, "which", return_value=None), \
             mock.patch.object(pattern_runner, "pkg_is_installed", return_value=False), \
             mock.patch.object(ui, "confirm", return_value=False):
            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = vernux._check_pattern_requires(pat_ports, "noob")
        self.assertFalse(ok)
        self.assertIn("iproute2", buf.getvalue())

    def test_read_only_command_v_translations_and_mode_confirm_parity(self):
        self.assertTrue(safety.is_read_only_command("command -v python3"))

        for level in ("green", "yellow", "red", "skull"):
            for m in ("noob", "learner", "pro"):
                self.assertEqual(
                    mode.requires_confirmation(m, level),
                    safety.requires_confirmation(level, m),
                )

        ip_text = ui._translate_stdout_noob(
            "wlan0: flags=4163<UP>\n        inet 10.0.0.42  netmask 255.255.255.0\n",
            "ifconfig | grep 'inet '",
        )
        self.assertIn("10.0.0.42", ip_text)

        du_text = ui._translate_stdout_noob("1.2G\tdownloads\n", "du -sh * | sort -rh | head -10")
        self.assertIn("1.2G", du_text)
        self.assertIn("downloads", du_text)

        grep_text = ui._translate_stdout_noob("app.py:12:def main():\n", "grep -rn 'main' .")
        self.assertIn("1 match", grep_text.lower())

    def test_noob_tldr_explain_and_explain_last_and_pattern_explain(self):
        fake_lib = {
            "rg": {
                "synopsis": "rg <pattern>",
                "category": "text",
                "description": "Ripgrep recursively searches directories.",
                "short": "Search text recursively.",
                "noob": "Ripgrep scans files fast.\n\nFor example:\n  rg hello",
                "learner": "# Search text\nrg hello",
                "examples": ["rg hello"],
                "source": "tldr-pages",
                "more_url": "https://github.com/BurntSushi/ripgrep",
            }
        }
        with mock.patch.object(explainer, "_load_library", return_value=fake_lib):
            noob_out = explainer.explain("rg", "noob")
        self.assertIn("Ripgrep scans files fast.", noob_out)
        self.assertIn("[tldr-pages]", noob_out)
        self.assertIn("explain last", noob_out)
        self.assertIn("learn mode", noob_out)

        sess = context.SessionContext()
        sess.log_command("files", "ls -la", 0)
        buf_last = io.StringIO()
        with redirect_stdout(buf_last):
            ok_last = vernux.handle_explain_last(sess, "noob")
        self.assertTrue(ok_last)
        out_last = buf_last.getvalue()
        self.assertIn("ls -la", out_last)
        self.assertIn("Piece by piece", out_last)

        with mock.patch.object(vernux.shutil, "which", return_value="/usr/bin/ifconfig"):
            buf_pat = io.StringIO()
            with redirect_stdout(buf_pat):
                ok_pat = vernux.handle_explain("show my ip", "noob", session=sess)
        self.assertTrue(ok_pat)
        self.assertIn("ifconfig | grep 'inet '", buf_pat.getvalue())

        # Natural learning mode switching in REPL ('teach me' -> learner, 'simple mode' -> noob)
        with mock.patch("builtins.input", side_effect=["teach me", "simple mode", "exit"]), \
             mock.patch.object(vernux, "set_value") as mock_set, \
             mock.patch.object(vernux, "load_profile", return_value={"brand": "generic"}), \
             mock.patch.object(vernux, "get_session", return_value=sess):
            buf_repl = io.StringIO()
            with redirect_stdout(buf_repl):
                vernux.repl("noob")
        self.assertEqual([c.args for c in mock_set.call_args_list], [("mode", "learner"), ("mode", "noob")])
        self.assertIn("LEARNER", buf_repl.getvalue())
        self.assertIn("Simple English mode active", buf_repl.getvalue())

    def test_cross_device_environment_packages_doctor_and_storage(self):
        # 1. Environment detection across Termux, macOS, WSL, and standard Linux
        with mock.patch.dict(os.environ, {"PREFIX": "/data/data/com.termux/files/usr", "TERMUX_VERSION": "0.118.1"}):
            self.assertEqual(device.detect_environment(), "termux")
        with mock.patch.dict(os.environ, {"PREFIX": "/usr/local"}, clear=False), \
             mock.patch.object(os.path, "isdir", return_value=False), \
             mock.patch.object(device.sys, "platform", "darwin"):
            env_vars = {k: v for k, v in os.environ.items() if k != "TERMUX_VERSION"}
            with mock.patch.dict(os.environ, env_vars, clear=True):
                self.assertEqual(device.detect_environment(), "macos")
        with mock.patch.object(os.path, "isdir", return_value=False), \
             mock.patch.object(device.sys, "platform", "linux"), \
             mock.patch.object(device, "_read_file", return_value="Linux version microsoft-standard-WSL2"):
            env_vars = {k: v for k, v in os.environ.items() if k not in ("TERMUX_VERSION", "PREFIX")}
            with mock.patch.dict(os.environ, env_vars, clear=True):
                self.assertEqual(device.detect_environment(), "wsl")

        # 2. Package manager adaptation across Termux, Debian/Ubuntu, Fedora, Arch, Alpine, macOS
        with mock.patch.object(packages, "detect_environment", return_value="linux"), \
             mock.patch.object(packages, "_sudo_prefix", return_value="sudo "):
            self.assertEqual(packages.adapt_pkg_command("pkg install git -y", "apt"), "sudo apt-get install -y git")
            self.assertEqual(packages.adapt_pkg_command("pkg update && pkg upgrade -y", "apt"), "sudo apt-get update && sudo apt-get upgrade -y")
            self.assertEqual(packages.adapt_pkg_command("pkg install git -y", "dnf"), "sudo dnf install -y git")
            self.assertEqual(packages.adapt_pkg_command("pkg install git -y", "pacman"), "sudo pacman -S --noconfirm git")
            self.assertEqual(packages.adapt_pkg_command("pkg install git -y", "apk"), "sudo apk add git")
            self.assertEqual(packages.adapt_pkg_command("pkg install git -y", "brew"), "brew install git")
        self.assertEqual(packages.adapt_pkg_command("pkg install git -y", "pkg"), "pkg install git -y")

        # Termux-only aliases shouldn't override apt/dnf native packages
        self.assertEqual(packages.resolve_name("gcc", pkg_mgr="pkg"), ("clang", True))
        self.assertEqual(packages.resolve_name("gcc", pkg_mgr="apt"), ("gcc", False))
        self.assertEqual(packages.resolve_name("python", pkg_mgr="apt"), ("python3", True))

        # 3. Doctor stays 20 checks on non-Android Linux without Android-only false warnings
        with mock.patch.object(doctor, "detect_environment", return_value="linux"), \
             mock.patch.object(doctor, "_run", return_value=("", 1)), \
             mock.patch("shutil.which", return_value=None):
            linux_checks = {c["name"]: c for c in doctor.run_all_checks()}
        self.assertEqual(len(linux_checks), 20)
        self.assertEqual(linux_checks["SD card / internal"]["status"], "ok")
        self.assertEqual(linux_checks["Brand quirks"]["status"], "ok")
        self.assertEqual(linux_checks["Wake lock available"]["status"], "ok")

        # 4. Storage & backup paths adapt cleanly across custom Termux prefix & Linux ~/Downloads
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = os.path.join(tmp, "home")
            fake_dl = os.path.join(fake_home, "Downloads")
            fake_t_dl = os.path.join(fake_home, "storage", "downloads")
            fake_prefix = os.path.join(tmp, "org.termux", "files", "usr")
            os.makedirs(fake_dl)
            os.makedirs(fake_t_dl)
            os.makedirs(fake_prefix)

            with mock.patch.object(pattern_runner, "detect_environment", return_value="linux"), \
                 mock.patch("os.path.expanduser", return_value=fake_home), \
                 mock.patch("os.path.isdir", side_effect=lambda p: p == fake_dl):
                linux_cp = vernux._resolve_device_storage_paths("cp -r demo /sdcard/Download/")
                linux_bk = vernux._resolve_device_storage_paths(
                    "tar -czf /sdcard/Download/b.tar.gz -C /data/data/com.termux/files ./home ./usr"
                )
            self.assertEqual(linux_cp, f"cp -r demo {fake_dl}/")
            self.assertIn(fake_dl, linux_bk)
            self.assertIn(f"-C {fake_home} .", linux_bk)

            with mock.patch.object(pattern_runner, "detect_environment", return_value="termux"), \
                 mock.patch.dict(os.environ, {"PREFIX": fake_prefix}), \
                 mock.patch("os.path.expanduser", return_value=fake_home), \
                 mock.patch("os.path.isdir", side_effect=lambda p: p in (fake_t_dl, fake_prefix)):
                termux_alt = vernux._resolve_device_storage_paths(
                    "tar -czf /sdcard/Download/b.tar.gz -C /data/data/com.termux/files ./home ./usr"
                )
            self.assertIn(fake_t_dl, termux_alt)
            self.assertIn(os.path.dirname(fake_prefix), termux_alt)

    def test_live_pty_regressions_open_dir_ram_makefile_and_recipe_branching(self):
        # 1. 'open <dir>' disambiguates to cd {path} instead of nano {filename}
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "llamdrop"))
            raw_match = matcher.match("open llamdrop")
            resolved = pattern_runner._prefer_directory_navigation("open llamdrop", raw_match, tmp)
            self.assertEqual(resolved["pattern"]["id"], "change_directory")
            self.assertEqual(resolved["params"].get("path"), "llamdrop")

        # 2. free -h human units ('7.4Gi', '3.9Gi') translate cleanly without ValueError
        free_h_out = "               total        used        free\nMem:           7.4Gi       3.9Gi       192Mi\n"
        ram_msg = ui._translate_stdout_noob(free_h_out, "free -h")
        self.assertIn("3.9GB", ram_msg)
        self.assertIn("7.4GB", ram_msg)

        # 3. 'make file check.txt' and 'create file check.txt' resolve to make_file (touch)
        for q in ("make file check.txt", "create file check.txt"):
            res = matcher.match(q)
            self.assertTrue(res["found"], f"Expected match for {q!r}")
            self.assertEqual(res["pattern"]["id"], "make_file")
            self.assertEqual(res["params"].get("filename"), "check.txt")

        # 4. Conditional checker steps control downstream step without skipping themselves
        checker_empty = {"id": "check_cfg", "conditional": True, "if_empty_run": "cfg_setup"}
        checker_contains = {"id": "check_key", "conditional": True, "if_output_contains": "no_key", "then_run": "make_key"}
        self.assertFalse(recipes._should_skip_step(checker_empty, "prev_non_empty", {}))
        self.assertFalse(recipes._should_skip_step(checker_contains, "unrelated_prev", {}))
        self.assertTrue(recipes._should_skip_step({"id": "cfg_setup"}, "", {}, skip_ids={"cfg_setup"}))

        # 5. push_project_to_github creates ~/.ssh cleanly before ssh-keygen and avoids user.name exit 1 fail
        all_recs = {r["id"]: r for r in recipes.load_recipes(force_reload=True)}
        gh_steps = {s["id"]: s for s in all_recs["push_project_to_github"]["steps"]}
        self.assertIn("|| true", gh_steps["check_git_config"]["command"])
        self.assertIn("mkdir -p ~/.ssh", gh_steps["ssh_keygen_step"]["command"])

    def test_new_everyday_patterns_and_read_only_safety(self):
        from modules import safety

        cases = [
            ("delete folder oldbox", "delete_folder"),
            ("move notes.txt to archive/", "move_file"),
            ("what time is it", "show_date_time"),
            ("who am i", "show_username"),
            ("count files", "count_files_here"),
            ("difference between a.txt and b.txt", "compare_files"),
            ("git diff", "git_diff"),
            ("switch branch", "git_checkout_branch"),
            ("create branch", "git_create_branch"),
            ("ping github.com", "ping_host"),
            ("public ip", "check_public_ip"),
            ("ssh to user@server", "ssh_connect"),
            ("format json", "pretty_print_json"),
            ("decode base64", "decode_base64"),
            ("kill process named http.server", "kill_process_by_name"),
            ("release wake lock", "termux_wake_unlock"),
            ("copy to clipboard", "copy_to_clipboard"),
            ("paste from clipboard", "paste_from_clipboard"),
            ("vibrate phone", "vibrate_phone"),
            ("uninstall pip package", "pip_uninstall"),
            ("pip upgrade requests", "pip_upgrade_package"),
            ("node version", "node_version"),
        ]
        for query, expected_id in cases:
            res = matcher.match(query)
            self.assertTrue(res["found"], f"Expected match for {query!r}")
            self.assertEqual(res["pattern"]["id"], expected_id, f"Wrong pattern for {query!r}")

        mv_res = matcher.match("move notes.txt to archive/")
        self.assertEqual(mv_res["params"].get("source"), "notes.txt")
        self.assertEqual(mv_res["params"].get("destination"), "archive/")
        self.assertEqual(matcher.extract_params("move a.txt to b/", mv_res["pattern"]).get("destination"), "b/")

        for safe_cmd in (
            "date",
            "whoami",
            "diff -u a.txt b.txt",
            "git diff",
            "python3 -m json.tool data.json",
            "node -v",
            "npm list",
            "git --version",
            "termux-clipboard-get",
            "echo 'aGVsbG8=' | base64 -d",
        ):
            self.assertTrue(safety.is_read_only_command(safe_cmd), f"Expected read-only: {safe_cmd!r}")

        for guarded_cmd in (
            "rm -r oldbox",
            "pkill -f http.server",
            "pip uninstall requests -y",
            "mv a.txt b/",
            "termux-clipboard-set 'hi'",
        ):
            self.assertFalse(safety.is_read_only_command(guarded_cmd), f"Expected guarded: {guarded_cmd!r}")

    def test_recipe_hardening_and_device_storage_fallbacks(self):
        from modules import device

        with mock.patch("os.path.isdir", return_value=False):
            df_linux = device.resolve_device_storage_paths("df -h /sdcard", env="linux")
        self.assertEqual(df_linux, f"df -h {os.path.expanduser('~')}")
        self.assertEqual(device.resolve_device_storage_paths("df -h /sdcard", env="termux"), "df -h /sdcard")
        self.assertTrue(device.check_task_compat("heavy_install", {"tier": "high", "ram": {"available_gb": 4.0}, "storage": {"internal_free_gb": 10.0}})["ok"])

        all_recs = {r["id"]: r for r in recipes.load_recipes(force_reload=True)}
        py_steps = {s["id"]: s for s in all_recs["setup_python_dev"]["steps"]}
        self.assertIn("--without-pip", py_steps["create_venv"]["command"])
        self.assertNotIn("&& cd ", py_steps["make_project_dir"]["command"])

        node_steps = {s["id"]: s for s in all_recs["setup_nodejs_project"]["steps"]}
        self.assertIn("(cd {project_name} &&", node_steps["npm_init"]["command"])
        self.assertIn("(cd {project_name} &&", node_steps["install_express"]["command"])

        yt_steps = {s["id"]: s for s in all_recs["download_youtube_video"]["steps"]}
        self.assertIn('"{url}"', yt_steps["download_video"]["command"])

        srv_steps = {s["id"]: s for s in all_recs["setup_local_web_server"]["steps"]}
        self.assertTrue(srv_steps["start_server"].get("interactive"))

        bk_steps = {s["id"]: s for s in all_recs["backup_termux"]["steps"]}
        self.assertIn("/sdcard/Download", bk_steps["create_backup"]["command"])
        self.assertIn("-C /data/data/com.termux/files", bk_steps["create_backup"]["command"])

        upd_steps = {s["id"]: s for s in all_recs["update_everything"]["steps"]}
        self.assertNotIn("xargs -r", upd_steps["pip_upgrade"]["command"])

    def test_expanded_pattern_catalog_quality_safety_and_matching(self):
        import re as _re
        from tools import build_patterns_db, review_patterns

        patterns = matcher.load_patterns(force_reload=True)
        self.assertGreaterEqual(len(patterns), 1800)

        seen_non_core = False
        for entry in patterns:
            src = entry.get("source_credit", "vernux")
            if src != "vernux":
                seen_non_core = True
            else:
                self.assertFalse(seen_non_core, f"Core pattern {entry['id']} appeared after generated entries")

            cmd = entry.get("command", "")
            noob = entry.get("description_noob", "").strip()
            self.assertTrue(noob, f"Empty description_noob on {entry['id']}")
            self.assertNotRegex(noob, r"\[[A-Za-z]+\]", f"Unstripped tldr bracket in {entry['id']}: {noob!r}")
            self.assertFalse(cmd.startswith(("<", "[", "{")), f"Non-command entry {entry['id']}: {cmd!r}")
            leftover_braces = _re.sub(r"\{[a-z][a-z0-9_]*\}", "", cmd)
            self.assertNotIn("{", leftover_braces, f"Malformed brace in {entry['id']}: {cmd!r}")
            self.assertNotIn("}", leftover_braces, f"Malformed brace in {entry['id']}: {cmd!r}")
            self.assertNotEqual(entry.get("safety"), "skull", f"Skull pattern shouldn't ship: {entry['id']}")

        # Curated Android & modern CLI core patterns + representative tldr tasks
        for q, expected_id in (
            ("termux toast hello", "termux_toast"),
            ("turn on flashlight", "termux_torch_on"),
            ("phone model", "android_device_model"),
            ("android version", "android_os_version"),
            ("nmap scan ports", "nmap_scan_ports"),
            ("bat show file with line numbers", "bat_show_file"),
            ("extract 7z archive backup.7z", "extract_7z_archive"),
        ):
            res = matcher.match(q)
            self.assertTrue(res["found"], f"Expected match for {q!r}")
            self.assertEqual(res["pattern"]["id"], expected_id, f"Wrong match for {q!r}")

        tmux_res = matcher.match("tmux start new session")
        self.assertTrue(tmux_res["found"])
        self.assertEqual(tmux_res["pattern"]["command"], "tmux")

        getprop_res = matcher.match("getprop android system properties")
        self.assertTrue(getprop_res["found"])
        self.assertEqual(getprop_res["pattern"]["command"], "getprop")

        rg_res = matcher.match("rg search pattern hello")
        self.assertTrue(rg_res["found"])
        self.assertTrue(rg_res["pattern"]["command"].startswith("rg "))
        self.assertEqual(rg_res["params"].get("text"), "hello")

        # Missing second param prompts cleanly instead of duplicating arg 1, while zip_folder keeps single-arg shortcut
        rsync_res = matcher.match("rsync sync notes.txt")
        self.assertTrue(rsync_res["found"])
        self.assertEqual(rsync_res["params"].get("source"), "notes.txt")
        self.assertEqual(rsync_res["params"].get("destination"), "<destination>")
        zip_res = matcher.match("zip folder myproject")
        self.assertTrue(zip_res["found"])
        self.assertEqual(zip_res["params"].get("output"), "myproject")
        self.assertEqual(zip_res["params"].get("folder"), "myproject")

        # Safety guards for newly supported read-only & exec-capable tools
        self.assertTrue(safety.is_read_only_command("getprop ro.product.model"))
        self.assertTrue(safety.is_read_only_command("stat app.py"))
        self.assertTrue(safety.is_read_only_command("fd --type f py"))
        self.assertFalse(safety.is_read_only_command("fd --exec rm {}"))
        self.assertTrue(safety.is_read_only_command("rg hello src/"))
        self.assertFalse(safety.is_read_only_command("rg --pre cat hello"))

        # Builder sanitizers reject keybindings/nested braces and clean noob descriptions
        self.assertIsNone(build_patterns_db._clean_tldr_command("<Ctrl x>"))
        self.assertIsNone(build_patterns_db._clean_tldr_command("mkdir -p {{path/{a,b}}}"))
        self.assertEqual(
            build_patterns_db._clean_tldr_command("grep {{[-r|--recursive]}} {{pattern}} {{path/to/file}}"),
            "grep --recursive {query} {filename}",
        )
        self.assertIn("Activate output", review_patterns.auto_noob_desc("clang", "Activate output of all warnings", "programming"))

    def test_updater_non_downgrade_and_build_db_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            data_dir.mkdir()
            pat_file = data_dir / "patterns.json"
            pat_file.write_text(json.dumps({"patterns": [{"id": "a"}, {"id": "b"}]}))
            with mock.patch.object(updater, "INSTALL_DIR", tmp), \
                 mock.patch.object(updater, "_fetch_raw", return_value=json.dumps({"patterns": [{"id": "a"}]})):
                res = updater.refresh_patterns(raw_base="https://example.com")
            self.assertFalse(res["ok"])
            self.assertEqual(len(json.loads(pat_file.read_text())["patterns"]), 2)

        with mock.patch.object(updater, "check_for_update", return_value={"available": False, "current_version": "0.9.2", "tag_name": "v0.9.1"}), \
             mock.patch.object(updater, "refresh_pkg_cache", return_value={"ok": True}) as mock_pkg, \
             mock.patch.object(updater, "refresh_patterns", return_value={"ok": True}) as mock_pat, \
             mock.patch.object(updater, "refresh_recipes", return_value={"ok": True}) as mock_rec, \
             mock.patch.object(updater, "refresh_library", return_value={"ok": True}):
            updater.run_full_update(verbose=False)
        for m in (mock_pkg, mock_pat, mock_rec):
            self.assertEqual(m.call_args.kwargs["raw_base"], "https://raw.githubusercontent.com/DeVenLucaz/Vernux/main")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_data = Path(tmp) / "data"
            tmp_data.mkdir()
            p_raw = json.dumps({"_comment": "keep-exact", "patterns": build_db.build_seed_patterns()}, indent=2)
            k_raw = json.dumps({"_comment": "keep-exact", "packages": build_db.build_seed_pkg_cache()}, indent=2)
            (tmp_data / "patterns.json").write_text(p_raw)
            (tmp_data / "pkg_cache.json").write_text(k_raw)
            with mock.patch.object(build_db, "DATA_DIR", tmp_data), \
                 mock.patch.object(build_db, "SRC_DIR", Path(tmp) / "missing_src"), \
                 mock.patch.object(sys, "argv", ["build_db.py"]):
                with redirect_stdout(io.StringIO()):
                    build_db.main()
            self.assertEqual((tmp_data / "patterns.json").read_text(), p_raw)
            self.assertEqual((tmp_data / "pkg_cache.json").read_text(), k_raw)

    def test_python38_annotation_compatibility_and_installer_syntax(self):
        import ast
        import subprocess
        py_files = (
            [ROOT / "vernux.py"]
            + sorted((ROOT / "modules").glob("*.py"))
            + sorted((ROOT / "tools").glob("*.py"))
            + sorted((ROOT / "tests").glob("*.py"))
        )
        for path in py_files:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            uses_pep585_or_604 = False
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    anns = [a.annotation for a in node.args.args + node.args.kwonlyargs if a.annotation]
                    if node.returns:
                        anns.append(node.returns)
                    for ann in anns:
                        seg = ast.get_source_segment(src, ann) or ""
                        if any(tok in seg for tok in ("list[", "dict[", "tuple[", "set[", "|")):
                            uses_pep585_or_604 = True
                            break
                elif isinstance(node, ast.AnnAssign) and node.annotation:
                    seg = ast.get_source_segment(src, node.annotation) or ""
                    if any(tok in seg for tok in ("list[", "dict[", "tuple[", "set[", "|")):
                        uses_pep585_or_604 = True
                if uses_pep585_or_604:
                    break
            if uses_pep585_or_604:
                self.assertIn(
                    "from __future__ import annotations",
                    src,
                    f"{path.relative_to(ROOT)} uses PEP 585/604 annotations without future import",
                )
        res = subprocess.run(["bash", "-n", str(ROOT / "install.sh")], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
