#!/usr/bin/env python3
"""Deterministic CLI entrypoint for repack-mac operations."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repack_mac.contracts import CommandEnvelope, ExitCode, make_envelope
from repack_mac.core import (
    build_uninstall_plan,
    inspect_inno_log,
    patch_cls_ini,
    patch_wine_plist,
    redact_log_text,
    run_doctor,
    threat_check_root,
    verify_md5_manifest,
)


def _emit(envelope: CommandEnvelope, as_json: bool) -> int:
    if as_json:
        print(json.dumps(envelope.to_dict(), indent=2))
    else:
        print(f"[{envelope.taxonomy}] {envelope.command}: {envelope.status}")
        for warn in envelope.warnings:
            print(f"  WARN: {warn}")
        for err in envelope.errors:
            print(f"  ERR:  {err}")
        if envelope.data:
            print(json.dumps(envelope.data, indent=2))
    return envelope.exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repack-mac",
        description="Deterministic Apple Silicon macOS repack verification & bundle utilities.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit strict versioned JSON envelope output.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check Apple Silicon, Rosetta 2, toolchain, and disk space.")
    p_doc.add_argument("--min-free-gib", type=float, default=12.0)
    p_doc.add_argument("--path", type=Path, default=None)
    p_doc.add_argument("--json", action="store_true", dest="sub_json")

    p_inno = sub.add_parser("inspect-inno", help="Parse UTF-16/UTF-8 Inno Setup installation logs.")
    p_inno.add_argument("log_path", type=Path)
    p_inno.add_argument("--json", action="store_true", dest="sub_json")

    p_cls = sub.add_parser("patch-cls", help="Patch CLS.ini FreeArc memory caps (CRLF-safe).")
    p_cls.add_argument("ini_path", type=Path)
    p_cls.add_argument("--dry-run", action="store_true")
    p_cls.add_argument("--json", action="store_true", dest="sub_json")

    p_md5 = sub.add_parser("verify-md5", help="Verify _Redist/*.md5 manifest with traversal/symlink guards.")
    p_md5.add_argument("manifest_path", type=Path)
    p_md5.add_argument("root_dir", type=Path)
    p_md5.add_argument("--json", action="store_true", dest="sub_json")

    p_plist = sub.add_parser(
        "patch-wine-plist",
        help="Validate or patch 1,071-byte CrossOver __TEXT,__info_plist inside wine64 / preloader.",
    )
    p_plist.add_argument("binary_path", type=Path)
    p_plist.add_argument("--bundle-id", required=True)
    p_plist.add_argument("--check", action="store_true")
    p_plist.add_argument("--json", action="store_true", dest="sub_json")

    p_threat = sub.add_parser("threat-check", help="Scan a repack root for escaping symlinks.")
    p_threat.add_argument("repack_root", type=Path)
    p_threat.add_argument("--json", action="store_true", dest="sub_json")

    p_redact = sub.add_parser("redact-log", help="Redact local macOS/Wine usernames from a log file.")
    p_redact.add_argument("input_path", type=Path)
    p_redact.add_argument("--out", type=Path, default=None)
    p_redact.add_argument("--json", action="store_true", dest="sub_json")

    p_uninst = sub.add_parser("uninstall-plan", help="Emit ordered dry-run clean-slate teardown plan.")
    p_uninst.add_argument("repack_root", type=Path)
    p_uninst.add_argument("--app-bundle", type=Path, default=None)
    p_uninst.add_argument("--bundle-id", default=None)
    p_uninst.add_argument("--dock-plist", type=Path, default=None)
    p_uninst.add_argument("--json", action="store_true", dest="sub_json")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    as_json = bool(args.json or getattr(args, "sub_json", False))

    if args.command == "doctor":
        env = run_doctor(min_free_gib=args.min_free_gib, target_path=args.path)
    elif args.command == "inspect-inno":
        env = inspect_inno_log(args.log_path)
    elif args.command == "patch-cls":
        env = patch_cls_ini(args.ini_path, dry_run=args.dry_run)
    elif args.command == "verify-md5":
        env = verify_md5_manifest(args.manifest_path, args.root_dir)
    elif args.command == "patch-wine-plist":
        env = patch_wine_plist(args.binary_path, bundle_id=args.bundle_id, check_only=args.check)
    elif args.command == "threat-check":
        env = threat_check_root(args.repack_root)
    elif args.command == "redact-log":
        if args.input_path.is_symlink() or not args.input_path.is_file():
            env = make_envelope(
                "redact-log",
                ExitCode.ERR_INPUT_UNTRUSTED,
                errors=[f"Input log must be a regular non-symlink file: {args.input_path}"],
            )
        else:
            raw = args.input_path.read_text(encoding="utf-8", errors="replace")
            redacted = redact_log_text(raw)
            if args.out is not None:
                args.out.write_text(redacted, encoding="utf-8")
            env = make_envelope(
                "redact-log",
                ExitCode.OK,
                data={
                    "input_path": str(args.input_path),
                    "out_path": str(args.out) if args.out else None,
                    "redacted_text": redacted if args.out is None else None,
                },
            )
    elif args.command == "uninstall-plan":
        env = build_uninstall_plan(
            repack_root=args.repack_root,
            app_bundle=args.app_bundle,
            bundle_id=args.bundle_id,
            dock_plist=args.dock_plist,
        )
    else:  # pragma: no cover
        parser.error(f"Unknown command: {args.command}")
        return 2

    return _emit(env, as_json=as_json)


if __name__ == "__main__":
    raise SystemExit(main())
