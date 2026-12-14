"""Automated offline unit & CLI tests for repack-mac."""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
SKILL_CLI = REPO_ROOT / "skills" / "repack-mac" / "scripts" / "repack_mac" / "cli.py"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tools.repack_mac  # noqa: E402,F401
from repack_mac.contracts import ExitCode, SCHEMA_VERSION  # noqa: E402
from repack_mac.core import (  # noqa: E402
    build_uninstall_plan,
    inspect_inno_log,
    patch_cls_ini,
    patch_wine_plist,
    redact_log_text,
    run_doctor,
    threat_check_root,
    verify_md5_manifest,
)


class TestRepackMacCLI(unittest.TestCase):
    def test_doctor_json_contract_and_low_disk_failure(self) -> None:
        env = run_doctor(min_free_gib=1_000_000.0, target_path=REPO_ROOT)
        payload = env.to_dict()
        self.assertEqual(payload["schema_version"], SCHEMA_VERSION)
        self.assertEqual(payload["command"], "doctor")
        self.assertEqual(payload["exit_code"], ExitCode.ERR_HOST_PREREQ)
        self.assertEqual(payload["taxonomy"], "ERR_HOST_PREREQ")
        self.assertEqual(payload["status"], "error")

    def test_inspect_inno_utf16_ignores_benign_url_and_host_cmd(self) -> None:
        env = inspect_inno_log(FIXTURES / "inno_utf16_success_with_url.log")
        self.assertEqual(env.exit_code, ExitCode.OK)
        self.assertEqual(env.data["encoding"], "utf-16")
        self.assertTrue(env.data["has_success_marker"])
        self.assertEqual(env.data["real_errors"], [])
        self.assertGreaterEqual(env.data["ignored_benign_count"], 3)

    def test_inspect_inno_detects_real_unarc_failure(self) -> None:
        env = inspect_inno_log(FIXTURES / "inno_utf8_unarc_fail.log")
        self.assertEqual(env.exit_code, ExitCode.ERR_INNO_LOG_FAILURE)
        self.assertEqual(env.taxonomy, "ERR_INNO_LOG_FAILURE")
        self.assertFalse(env.data["has_success_marker"])
        self.assertGreaterEqual(len(env.data["real_errors"]), 2)

    def test_patch_cls_preserves_crlf_and_adds_missing_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ini = Path(tmp) / "CLS.ini"
            shutil.copy2(FIXTURES / "CLS_sample.ini", ini)
            env = patch_cls_ini(ini)
            self.assertEqual(env.exit_code, ExitCode.OK)
            self.assertTrue(env.data["changed"])
            raw = ini.read_bytes()
            self.assertIn(b"\r\n", raw)
            text = raw.decode("utf-8")
            self.assertIn("Memory=512m", text)
            self.assertIn("MaxMemoryUsage=1280m", text)
            self.assertIn("[magic2l]\r\nMaxMemoryUsage=1024m", text)

            # Second run is idempotent
            env2 = patch_cls_ini(ini)
            self.assertFalse(env2.data["changed"])

    def test_verify_md5_valid_and_blocks_path_traversal(self) -> None:
        ok_env = verify_md5_manifest(FIXTURES / "manifest_valid.md5", FIXTURES)
        self.assertEqual(ok_env.exit_code, ExitCode.OK)
        self.assertEqual(ok_env.data["verified"], 1)

        bad_env = verify_md5_manifest(FIXTURES / "manifest_traversal.md5", FIXTURES)
        self.assertEqual(bad_env.exit_code, ExitCode.ERR_INPUT_UNTRUSTED)
        self.assertEqual(bad_env.taxonomy, "ERR_INPUT_UNTRUSTED")

    def test_verify_md5_mismatch_and_symlink_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "game.bin"
            target.write_bytes(b"corrupted")
            manifest = root / "test.md5"
            manifest.write_text("00000000000000000000000000000000 *game.bin\n", encoding="utf-8")
            mismatch = verify_md5_manifest(manifest, root)
            self.assertEqual(mismatch.exit_code, ExitCode.ERR_HASH_MISMATCH)

            link = root / "escape.bin"
            os.symlink("/etc/hosts", link)
            manifest.write_text("00000000000000000000000000000000 *escape.bin\n", encoding="utf-8")
            sym_err = verify_md5_manifest(manifest, root)
            self.assertEqual(sym_err.exit_code, ExitCode.ERR_INPUT_UNTRUSTED)

    def test_patch_wine_plist_preserves_1071_bytes_and_4gb_reserve_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_stub = Path(tmp) / "wine64"
            prefix_pad = b"\x00\xfe\xed\xfa" * 16
            suffix_pad = b"\x00" * 32
            original_plist = (FIXTURES / "wine_info_plist_sample.xml").read_bytes()
            self.assertEqual(len(original_plist), 1071)
            bin_stub.write_bytes(prefix_pad + original_plist + suffix_pad)

            env = patch_wine_plist(bin_stub, bundle_id="com.example.testgame")
            self.assertEqual(env.exit_code, ExitCode.OK)
            self.assertTrue(env.data["changed"])
            self.assertEqual(env.data["plist_length"], 1071)
            self.assertTrue(env.data["replaced_id"])
            self.assertTrue(env.data["removed_lsui_element"])
            self.assertTrue(env.data["preserved_4gb_reserve_name"])

            patched_bytes = bin_stub.read_bytes()
            self.assertEqual(len(patched_bytes), len(prefix_pad) + 1071 + len(suffix_pad))
            self.assertIn(b"<string>com.example.testgame</string>", patched_bytes)
            self.assertNotIn(b"<key>LSUIElement</key>", patched_bytes)
            self.assertIn(b"CrossOver-Hosted Application", patched_bytes)

            # Check-only pass after patching succeeds with changed=False
            chk = patch_wine_plist(bin_stub, bundle_id="com.example.testgame", check_only=True)
            self.assertEqual(chk.exit_code, ExitCode.OK)
            self.assertFalse(chk.data["changed"])

    def test_patch_wine_plist_rejects_overlong_bundle_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_stub = Path(tmp) / "wine64"
            bin_stub.write_bytes((FIXTURES / "wine_info_plist_sample.xml").read_bytes())
            env = patch_wine_plist(bin_stub, bundle_id="com." + ("x" * 90))
            self.assertEqual(env.exit_code, ExitCode.ERR_BUNDLE_PLIST)

    def test_redact_log_and_threat_check_escaping_symlink(self) -> None:
        raw = (FIXTURES / "log_pii_sample.txt").read_text(encoding="utf-8")
        redacted = redact_log_text(raw)
        self.assertNotIn("alice", redacted)
        self.assertIn("/Users/<REDACTED>/Downloads", redacted)
        self.assertIn(r"C:\users\<REDACTED>\AppData", redacted)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            os.symlink("/Users", root / "z_escape")
            res = threat_check_root(root)
            self.assertEqual(res.exit_code, ExitCode.ERR_INPUT_UNTRUSTED)
            self.assertEqual(len(res.data["escaping_symlinks"]), 1)

    def test_uninstall_plan_orders_tcc_before_lsregister_and_resolves_dock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "GameRepack"
            prefix = root / "_mac" / "prefix" / "dosdevices"
            prefix.mkdir(parents=True)
            os.symlink("/", prefix / "z:")

            dock_plist = Path(tmp) / "com.apple.dock.plist"
            with dock_plist.open("wb") as fh:
                plistlib.dump(
                    {
                        "persistent-apps": [
                            {"tile-data": {"bundle-identifier": "com.apple.Safari"}},
                            {"tile-data": {"bundle-identifier": "com.example.mygame"}},
                        ]
                    },
                    fh,
                )

            env = build_uninstall_plan(
                repack_root=root,
                app_bundle=Path("/Applications/MyGame.app"),
                bundle_id="com.example.mygame",
                dock_plist=dock_plist,
            )
            self.assertEqual(env.exit_code, ExitCode.OK)
            self.assertEqual(env.data["dock_persistent_apps_index"], 1)
            self.assertEqual(env.data["prefix_symlink_count"], 1)
            step_names = [s["step"] for s in env.data["ordered_steps"]]
            self.assertLess(step_names.index("2_tcc_reset"), step_names.index("3_lsregister_unregister"))

    def test_subprocess_cli_both_repo_shim_and_skill_script(self) -> None:
        for cmd in (
            [sys.executable, "-m", "tools.repack_mac.cli", "inspect-inno", "--json", str(FIXTURES / "inno_utf16_success_with_url.log")],
            [sys.executable, str(SKILL_CLI), "inspect-inno", "--json", str(FIXTURES / "inno_utf16_success_with_url.log")],
        ):
            proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed = json.loads(proc.stdout)
            self.assertEqual(parsed["taxonomy"], "OK")
            self.assertTrue(parsed["data"]["has_success_marker"])


if __name__ == "__main__":
    unittest.main()
