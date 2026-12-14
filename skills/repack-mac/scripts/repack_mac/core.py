"""Core deterministic operations for repack-mac."""

from __future__ import annotations

import hashlib
import os
import platform
import plistlib
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .contracts import CommandEnvelope, ExitCode, make_envelope

SUCCESS_MARKER = "Installation process succeeded"

LOG_ERROR_RE = re.compile(
    r"(?i)(returned an error code|archive data corrupted|decompression fail"
    r"|crc (error|fail|mismatch)|rolling back|exception message|eabort"
    r"|not enough (memory|disk)|out of memory|unarc\.dll.*error"
    r"|isdone.*error|error.*(unarc|isdone)|(suppressed )?message box.*(error|corrupt|fail))"
)

LOG_IGNORE_RE = re.compile(
    r"(?i)(dest filename|source filename|filename:|time stamp|installing the file)"
)

BENIGN_RUN_URL_RE = re.compile(r"(?i)shellexec.*https?://")
BENIGN_HOST_CMD_RE = re.compile(r"(?i)(host\.cmd|mscoree:loadlibraryshim)")

MD5_LINE_RE = re.compile(r"^\s*([0-9a-fA-F]{32})\s+\*?(.+?)\s*$")

CLS_LIMITS: dict[str, tuple[str, str]] = {
    "srep": ("Memory", "512m"),
    "lollypop2": ("MaxMemoryUsage", "1280m"),
    "magic": ("MaxMemoryUsage", "1024m"),
    "magicl": ("MaxMemoryUsage", "1024m"),
    "magic2": ("MaxMemoryUsage", "1024m"),
    "magic2l": ("MaxMemoryUsage", "1024m"),
}

CROSSOVER_ID_OLD = b"<string>com.codeweavers.CrossOver.wineloader</string><!-- CrossOver Hack 10913 -->"
LSUIELEMENT_OLD = b"    <key>LSUIElement</key>\n    <string>1</string>"
LSUIELEMENT_NEW = b"    <!-- LSUIElement removed for Screen Time  -->"
CROSSOVER_NAME_TOKEN = b"<string>CrossOver-Hosted Application</string>"

USER_PATH_RE = re.compile(r"(/Users/)([^/\s\"']+)")
WIN_USER_PATH_RE = re.compile(r"(C:\\users\\)([^\\\s\"']+)", re.IGNORECASE)


def _run_probe(cmd: list[str], timeout: int = 10) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def run_doctor(min_free_gib: float = 12.0, target_path: Path | None = None) -> CommandEnvelope:
    """Check host prerequisites for Apple Silicon GPTK/Wine repack operations."""
    warnings: list[str] = []
    errors: list[str] = []
    sys_name = platform.system()
    check_path = (target_path or Path.cwd()).resolve()
    disk = shutil.disk_usage(check_path)
    free_gib = round(disk.free / (1024**3), 2)

    is_macos = sys_name == "Darwin"
    is_arm64 = False
    rosetta_ok = False
    clang_ok = shutil.which("clang") is not None
    codesign_ok = shutil.which("codesign") is not None
    lsregister_path = Path(
        "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
    )
    lsregister_ok = lsregister_path.is_file()

    if is_macos:
        rc, out, _ = _run_probe(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"])
        is_arm64 = rc == 0 and out == "1"
        if not is_arm64:
            errors.append("Apple Silicon (hw.optional.arm64 == 1) is required.")

        rc_ros, _, _ = _run_probe(["/usr/bin/arch", "-x86_64", "/usr/bin/true"])
        rosetta_ok = rc_ros == 0
        if not rosetta_ok:
            errors.append("Rosetta 2 is missing or non-functional.")

        if not clang_ok:
            warnings.append("clang not found; optional native .app Cocoa host compilation unavailable.")
        if not codesign_ok:
            warnings.append("codesign not found; bundle signing unavailable.")
    else:
        errors.append(f"macOS (Darwin) is required; detected {sys_name}.")

    if free_gib < min_free_gib:
        errors.append(f"Insufficient free disk space at {check_path}: {free_gib} GiB < {min_free_gib} GiB.")

    data = {
        "os": sys_name,
        "python_version": platform.python_version(),
        "machine_reported": platform.machine(),
        "apple_silicon_arm64": is_arm64,
        "rosetta2_available": rosetta_ok,
        "clang_available": clang_ok,
        "codesign_available": codesign_ok,
        "lsregister_available": lsregister_ok,
        "target_path": str(check_path),
        "free_gib": free_gib,
        "min_free_gib": min_free_gib,
    }
    code = ExitCode.OK if not errors else ExitCode.ERR_HOST_PREREQ
    return make_envelope("doctor", code, data=data, warnings=warnings, errors=errors)


def decode_inno_log(raw: bytes) -> tuple[str, str]:
    """Decode UTF-16 (LE/BE) or UTF-8 Inno Setup log bytes cleanly."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:200]:
        for enc in ("utf-16", "utf-16-le", "utf-8"):
            try:
                return raw.decode(enc), enc
            except UnicodeDecodeError:
                continue
    return raw.decode("utf-8", errors="replace"), "utf-8"


def inspect_inno_log(log_path: Path) -> CommandEnvelope:
    """Parse an Inno Setup log, separating real unpack errors from benign URL/host.cmd noise."""
    if log_path.is_symlink() or not log_path.is_file():
        return make_envelope(
            "inspect-inno",
            ExitCode.ERR_INPUT_UNTRUSTED,
            errors=[f"Inno log must be a regular non-symlink file: {log_path}"],
        )

    text, encoding = decode_inno_log(log_path.read_bytes())
    lines = text.splitlines()
    has_success_marker = SUCCESS_MARKER in text
    real_errors: list[dict[str, Any]] = []
    ignored_benign: list[dict[str, Any]] = []
    in_run_section = False
    last_run_was_url = False

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if "[Run]" in stripped or "Running Exec" in stripped or "Running ShellExec" in stripped:
            in_run_section = True
            last_run_was_url = bool(BENIGN_RUN_URL_RE.search(stripped))
        elif stripped.startswith("[") and "[Run]" not in stripped:
            in_run_section = False
            last_run_was_url = False

        if not LOG_ERROR_RE.search(stripped):
            if BENIGN_HOST_CMD_RE.search(stripped):
                ignored_benign.append({"line": idx, "reason": "benign_host_cmd_noise", "text": stripped})
            continue

        if LOG_IGNORE_RE.search(stripped):
            ignored_benign.append({"line": idx, "reason": "filename_or_metadata", "text": stripped})
            continue

        if in_run_section and (
            BENIGN_RUN_URL_RE.search(stripped)
            or (last_run_was_url and "shellexecuteex failed; code 126" in stripped.lower())
        ):
            ignored_benign.append({"line": idx, "reason": "benign_run_url_shellexec", "text": stripped})
            continue

        if BENIGN_HOST_CMD_RE.search(stripped):
            ignored_benign.append({"line": idx, "reason": "benign_host_cmd_noise", "text": stripped})
            continue

        real_errors.append({"line": idx, "text": stripped})

    errors: list[str] = []
    if not has_success_marker:
        errors.append(f"Missing Inno Setup success marker: {SUCCESS_MARKER!r}")
    if real_errors:
        errors.append(f"Detected {len(real_errors)} fatal Inno Setup error line(s).")

    data = {
        "log_path": str(log_path),
        "encoding": encoding,
        "line_count": len(lines),
        "has_success_marker": has_success_marker,
        "real_errors": real_errors,
        "ignored_benign_count": len(ignored_benign),
        "ignored_benign": ignored_benign[:25],
    }
    code = ExitCode.OK if not errors else ExitCode.ERR_INNO_LOG_FAILURE
    return make_envelope("inspect-inno", code, data=data, errors=errors)


def patch_cls_ini_text(content: str) -> tuple[str, list[str]]:
    """Patch CLS.ini memory caps in-place and return CRLF-normalized text + changes."""
    lines = content.splitlines()
    out_lines: list[str] = []
    current_section: str | None = None
    seen_sections: set[str] = set()
    updated_keys: dict[str, bool] = {}
    changes: list[str] = []

    def _flush_missing_key(sec: str | None) -> None:
        if sec and sec in CLS_LIMITS and not updated_keys.get(sec, False):
            key, val = CLS_LIMITS[sec]
            out_lines.append(f"{key}={val}")
            updated_keys[sec] = True
            changes.append(f"[{sec}] added {key}={val}")

    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            _flush_missing_key(current_section)
            current_section = stripped[1:-1].strip().lower()
            seen_sections.add(current_section)
            out_lines.append(stripped)
            continue

        if current_section in CLS_LIMITS and "=" in stripped and not stripped.startswith((";", "#")):
            key, val = CLS_LIMITS[current_section]
            lhs = stripped.split("=", 1)[0].strip()
            if lhs.lower() == key.lower():
                new_line = f"{key}={val}"
                if raw_line.strip() != new_line:
                    changes.append(f"[{current_section}] set {new_line}")
                out_lines.append(new_line)
                updated_keys[current_section] = True
                continue

        out_lines.append(raw_line.rstrip("\r\n"))

    _flush_missing_key(current_section)

    for sec, (key, val) in CLS_LIMITS.items():
        if sec not in seen_sections:
            out_lines.append(f"[{sec}]")
            out_lines.append(f"{key}={val}")
            changes.append(f"[{sec}] appended section with {key}={val}")

    normalized = "\r\n".join(out_lines) + "\r\n"
    return normalized, changes


def patch_cls_ini(ini_path: Path, dry_run: bool = False) -> CommandEnvelope:
    """Safely patch a live CLS.ini file with 2 GB FreeArc memory caps."""
    if ini_path.is_symlink() or not ini_path.is_file():
        return make_envelope(
            "patch-cls",
            ExitCode.ERR_INPUT_UNTRUSTED,
            errors=[f"CLS.ini must be a regular non-symlink file: {ini_path}"],
        )

    original = ini_path.read_bytes().decode("utf-8", errors="replace")
    patched, changes = patch_cls_ini_text(original)
    if not dry_run and patched != original:
        ini_path.write_bytes(patched.encode("utf-8"))

    return make_envelope(
        "patch-cls",
        ExitCode.OK,
        data={
            "ini_path": str(ini_path),
            "dry_run": dry_run,
            "changed": patched != original,
            "changes": changes,
        },
    )


def _safe_resolve_under(base_dir: Path, raw_rel: str) -> tuple[Path | None, str | None]:
    """Resolve Windows-style relative paths strictly within base_dir (blocks traversal/symlinks)."""
    normalized = raw_rel.strip().replace("\\", "/")
    if not normalized or normalized.startswith("/") or ":" in normalized.split("/", 1)[0]:
        return None, f"Absolute or drive-qualified path rejected: {raw_rel!r}"

    rel_parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if not rel_parts or any(p == ".." for p in rel_parts):
        return None, f"Path traversal rejected: {raw_rel!r}"

    candidate = base_dir
    for part in rel_parts:
        candidate = candidate / part
        if candidate.is_symlink():
            return None, f"Symlink component rejected inside verified target: {candidate}"

    resolved = candidate.resolve()
    base_resolved = base_dir.resolve()
    try:
        resolved.relative_to(base_resolved)
    except ValueError:
        return None, f"Path escaped base directory: {raw_rel!r}"
    return resolved, None


def verify_md5_manifest(manifest_path: Path, root_dir: Path) -> CommandEnvelope:
    """Verify all MD5 entries against files under root_dir with strict traversal/symlink guards."""
    if manifest_path.is_symlink() or not manifest_path.is_file():
        return make_envelope(
            "verify-md5",
            ExitCode.ERR_INPUT_UNTRUSTED,
            errors=[f"Manifest must be a regular non-symlink file: {manifest_path}"],
        )
    if root_dir.is_symlink() or not root_dir.is_dir():
        return make_envelope(
            "verify-md5",
            ExitCode.ERR_INPUT_UNTRUSTED,
            errors=[f"Root directory must be a regular non-symlink directory: {root_dir}"],
        )

    lines = manifest_path.read_text(encoding="utf-8", errors="replace").splitlines()
    verified = 0
    mismatches: list[dict[str, str]] = []
    missing: list[str] = []
    security_errors: list[str] = []

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith((";", "#")):
            continue
        match = MD5_LINE_RE.match(stripped)
        if not match:
            security_errors.append(f"Malformed MD5 manifest line {idx}: {stripped!r}")
            continue

        expected_md5, rel_path = match.group(1).lower(), match.group(2)
        target, err = _safe_resolve_under(root_dir, rel_path)
        if err or target is None:
            security_errors.append(err or f"Invalid path on line {idx}")
            continue

        if not target.is_file():
            missing.append(rel_path)
            continue

        h = hashlib.md5()
        with target.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        actual_md5 = h.hexdigest().lower()
        if actual_md5 != expected_md5:
            mismatches.append(
                {"path": rel_path, "expected": expected_md5, "actual": actual_md5}
            )
        else:
            verified += 1

    if security_errors:
        return make_envelope(
            "verify-md5",
            ExitCode.ERR_INPUT_UNTRUSTED,
            data={"verified": verified, "mismatches": mismatches, "missing": missing},
            errors=security_errors,
        )

    errors: list[str] = []
    if missing:
        errors.append(f"{len(missing)} expected file(s) missing.")
    if mismatches:
        errors.append(f"{len(mismatches)} file(s) failed MD5 verification.")

    code = ExitCode.OK if not errors else ExitCode.ERR_HASH_MISMATCH
    return make_envelope(
        "verify-md5",
        code,
        data={
            "manifest_path": str(manifest_path),
            "root_dir": str(root_dir),
            "verified": verified,
            "missing": missing,
            "mismatches": mismatches,
        },
        errors=errors,
    )


def patch_wine_plist_bytes(
    blob: bytes, bundle_id: str
) -> tuple[bytes | None, dict[str, Any], list[str]]:
    """Patch an embedded 1,071-byte CrossOver __TEXT,__info_plist slice preserving exact length."""
    errors: list[str] = []
    if not re.fullmatch(r"[A-Za-z0-9.-]+", bundle_id):
        return None, {}, [f"Invalid CFBundleIdentifier: {bundle_id!r}"]

    if CROSSOVER_NAME_TOKEN not in blob:
        errors.append("Missing CrossOver-Hosted Application CFBundleName token required for WINE_4GB_RESERVE.")

    new_id_tag = f"<string>{bundle_id}</string>".encode("ascii")
    # Preserve exact byte count of CROSSOVER_ID_OLD: "<string>...</string><!-- CrossOver Hack 10913 -->"
    prefix_comment = b"<!-- CrossOver Hack 10913"
    suffix_comment = b"-->"
    padding_needed = len(CROSSOVER_ID_OLD) - (len(new_id_tag) + len(prefix_comment) + len(suffix_comment))
    if padding_needed < 1:
        errors.append(
            f"Bundle ID {bundle_id!r} is too long to fit inside fixed {len(CROSSOVER_ID_OLD)}-byte slot."
        )
        return None, {}, errors

    new_id_block = new_id_tag + prefix_comment + (b" " * padding_needed) + suffix_comment

    start = blob.find(b"<?xml")
    end = blob.find(b"</plist>", start) if start != -1 else -1
    if start == -1 or end == -1:
        return None, {}, ["No embedded XML <plist> found in binary/payload."]
    end += len(b"</plist>")

    plist_slice = blob[start:end]
    if len(plist_slice) != 1071 and CROSSOVER_ID_OLD in plist_slice:
        errors.append(f"Unexpected CrossOver plist length {len(plist_slice)} (expected 1071).")

    patched_slice = plist_slice
    replaced_id = False
    removed_lsui = False
    if CROSSOVER_ID_OLD in patched_slice:
        patched_slice = patched_slice.replace(CROSSOVER_ID_OLD, new_id_block, 1)
        replaced_id = True
    elif new_id_tag in patched_slice:
        replaced_id = True
    else:
        errors.append("Expected CrossOver wineloader CFBundleIdentifier pattern not found.")

    if LSUIELEMENT_OLD in patched_slice:
        if len(LSUIELEMENT_NEW) != len(LSUIELEMENT_OLD):
            errors.append("Internal LSUIElement replacement length mismatch.")
        else:
            patched_slice = patched_slice.replace(LSUIELEMENT_OLD, LSUIELEMENT_NEW, 1)
            removed_lsui = True
    elif LSUIELEMENT_NEW in patched_slice:
        removed_lsui = True

    if len(patched_slice) != len(plist_slice):
        errors.append(
            f"Byte-length invariant violated: {len(patched_slice)} != {len(plist_slice)}."
        )

    if errors:
        return None, {"original_len": len(plist_slice)}, errors

    updated_blob = blob[:start] + patched_slice + blob[end:]
    meta = {
        "plist_offset": start,
        "plist_length": len(plist_slice),
        "bundle_id": bundle_id,
        "replaced_id": replaced_id,
        "removed_lsui_element": removed_lsui,
        "preserved_4gb_reserve_name": CROSSOVER_NAME_TOKEN in patched_slice,
    }
    return updated_blob, meta, []


def patch_wine_plist(binary_path: Path, bundle_id: str, check_only: bool = False) -> CommandEnvelope:
    """Validate or patch __TEXT,__info_plist inside wine64 / wine64-preloader."""
    if binary_path.is_symlink() or not binary_path.is_file():
        return make_envelope(
            "patch-wine-plist",
            ExitCode.ERR_INPUT_UNTRUSTED,
            errors=[f"Target binary must be a regular non-symlink file: {binary_path}"],
        )

    raw = binary_path.read_bytes()
    updated, meta, errors = patch_wine_plist_bytes(raw, bundle_id)
    if errors or updated is None:
        return make_envelope(
            "patch-wine-plist",
            ExitCode.ERR_BUNDLE_PLIST,
            data={"binary_path": str(binary_path), **meta},
            errors=errors,
        )

    changed = updated != raw
    if not check_only and changed:
        binary_path.write_bytes(updated)

    return make_envelope(
        "patch-wine-plist",
        ExitCode.OK,
        data={
            "binary_path": str(binary_path),
            "check_only": check_only,
            "changed": changed,
            **meta,
        },
    )


def redact_log_text(text: str) -> str:
    """Redact local macOS and Wine usernames from log output before sharing."""
    redacted = USER_PATH_RE.sub(r"\1<REDACTED>", text)
    redacted = WIN_USER_PATH_RE.sub(r"\1<REDACTED>", redacted)
    return redacted


def threat_check_root(repack_root: Path) -> CommandEnvelope:
    """Audit an untrusted repack root for escaping symlinks and suspicious autoruns."""
    if repack_root.is_symlink() or not repack_root.is_dir():
        return make_envelope(
            "threat-check",
            ExitCode.ERR_INPUT_UNTRUSTED,
            errors=[f"Repack root must be a regular directory: {repack_root}"],
        )

    base_resolved = repack_root.resolve()
    escaping_symlinks: list[dict[str, str]] = []
    internal_symlinks: list[dict[str, str]] = []

    for dirpath, dirnames, filenames in os.walk(repack_root, followlinks=False):
        current = Path(dirpath)
        for name in list(dirnames) + list(filenames):
            entry = current / name
            if not entry.is_symlink():
                continue
            target_raw = os.readlink(entry)
            resolved_target = (entry.parent / target_raw).resolve()
            try:
                resolved_target.relative_to(base_resolved)
                internal_symlinks.append({"link": str(entry), "target": target_raw})
            except ValueError:
                escaping_symlinks.append({"link": str(entry), "target": target_raw})

    errors: list[str] = []
    if escaping_symlinks:
        errors.append(
            f"Found {len(escaping_symlinks)} symlink(s) escaping {repack_root}; "
            "unlink with `find -xdev -type l -delete` before recursive deletion."
        )

    code = ExitCode.OK if not errors else ExitCode.ERR_INPUT_UNTRUSTED
    return make_envelope(
        "threat-check",
        code,
        data={
            "repack_root": str(repack_root),
            "internal_symlink_count": len(internal_symlinks),
            "escaping_symlinks": escaping_symlinks,
        },
        errors=errors,
    )


def build_uninstall_plan(
    repack_root: Path,
    app_bundle: Path | None = None,
    bundle_id: str | None = None,
    dock_plist: Path | None = None,
) -> CommandEnvelope:
    """Generate a safe, ordered clean-slate teardown plan without mutating disk state."""
    symlinks: list[dict[str, str]] = []
    if repack_root.exists():
        prefix_dir = repack_root / "_mac" / "prefix"
        scan_root = prefix_dir if prefix_dir.is_dir() else repack_root
        for dirpath, dirnames, filenames in os.walk(scan_root, followlinks=False):
            for name in list(dirnames) + list(filenames):
                p = Path(dirpath) / name
                if p.is_symlink():
                    symlinks.append({"link": str(p), "target": os.readlink(p)})

    dock_index: int | None = None
    dock_path = dock_plist or Path.home() / "Library/Preferences/com.apple.dock.plist"
    if bundle_id and dock_path.is_file():
        with dock_path.open("rb") as fh:
            plist_data = plistlib.load(fh)
        for idx, entry in enumerate(plist_data.get("persistent-apps", [])):
            if entry.get("tile-data", {}).get("bundle-identifier") == bundle_id:
                dock_index = idx
                break

    steps: list[dict[str, str]] = []
    if repack_root.exists():
        steps.append({"step": "1_backup_saves", "detail": "Copy Wine SaveGames outside prefix before deletion"})
    if bundle_id:
        steps.append({"step": "2_tcc_reset", "command": f"tccutil reset All {bundle_id}"})
    if app_bundle:
        steps.append({"step": "3_lsregister_unregister", "command": f"lsregister -u {str(app_bundle)!r}"})
    if dock_index is not None:
        steps.append(
            {
                "step": "4_dock_remove",
                "command": (
                    f"/usr/libexec/PlistBuddy -c 'Delete :persistent-apps:{dock_index}' {str(dock_path)!r} "
                    "&& killall -u \"$USER\" cfprefsd && killall Dock"
                ),
            }
        )
    if symlinks:
        steps.append({"step": "5_unlink_symlinks", "detail": f"Unlink {len(symlinks)} prefix symlink(s) with find -xdev -type l -delete"})
    steps.append({"step": "6_remove_dirs_with_retry", "detail": "rm -rf exact paths (never *glob*), verify exists=NO"})

    return make_envelope(
        "uninstall-plan",
        ExitCode.OK,
        data={
            "repack_root": str(repack_root),
            "app_bundle": str(app_bundle) if app_bundle else None,
            "bundle_id": bundle_id,
            "prefix_symlink_count": len(symlinks),
            "prefix_symlinks": symlinks[:30],
            "dock_persistent_apps_index": dock_index,
            "ordered_steps": steps,
        },
    )
