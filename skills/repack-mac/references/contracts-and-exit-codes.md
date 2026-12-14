# Machine-Readable I/O Contracts, Exit Codes & Threat Model

All deterministic helper commands in `scripts/repack_mac/cli.py` (and `python3 -m tools.repack_mac.cli`) emit a versioned JSON envelope when invoked with `--json`.

## 1. JSON Envelope (`schema_version = "1.0"`)

```json
{
  "schema_version": "1.0",
  "command": "inspect-inno",
  "status": "ok",
  "exit_code": 0,
  "taxonomy": "OK",
  "data": {},
  "warnings": [],
  "errors": []
}
```

- `status`: `"ok"` (`exit_code == 0` and no warnings), `"warn"` (`exit_code == 0` with warnings), or `"error"` (`exit_code != 0`).
- Agents hand off step results by reading `exit_code`, `taxonomy`, and `data` rather than scraping free-form prose.

## 2. Canonical Exit-Code Ladder & Failure Taxonomy

| Exit Code | Taxonomy | Meaning | Next Action |
| :---: | :--- | :--- | :--- |
| `0` | `OK` | Validation/operation passed | Proceed to next pipeline stage |
| `2` | `ERR_HOST_PREREQ` | Non-arm64 host, Rosetta 2 missing, or low disk | Fix host prerequisites or free disk space |
| `3` | `ERR_INPUT_UNTRUSTED` | Path traversal (`..`, drive/abs path), escaping symlink, or invalid input file | Abort immediately; inspect untrusted manifest/prefix |
| `4` | `ERR_INNO_LOG_FAILURE` | Missing `Installation process succeeded` or unignored Inno error | Wipe target subdir and advance retry matrix (`ram2g` -> `AVX+ram2g`) |
| `5` | `ERR_HASH_MISMATCH` | Missing game file or MD5 mismatch against `_Redist/*.md5` | Re-download/re-verify `.bin` parts and retry |
| `6` | `ERR_BUNDLE_PLIST` | `__TEXT,__info_plist` length != 1,071 bytes, missing `CrossOver-Hosted Application`, or overlong bundle ID | Re-copy pristine GPTK `wine64`/`wine64-preloader` and shorten bundle ID |
| `7` | `ERR_MACOS_POLICY` | SIP (`rc=150`), missing `com.apple.private.screen-time` XPC entitlement, or `USUsageTrust` (`-67050`) | Expected for ad-hoc/Development builds; use Developer ID Application (`.1.13`) for trusted Screen Time telemetry |

## 3. Untrusted Input Threat Checklist

- **Never use `sudo`** for `setup.exe`, Wine, or clean-slate teardown of user-owned bundles.
- **Verify manifests with `repack-mac verify-md5`** (blocks `..`, leading `/`, drive letters, and symlinks inside `Game/`).
- **Audit prefix symlinks with `repack-mac threat-check`** before `du`, `cp`, `rsync`, or `rm -rf` (Wine links `dosdevices/z: -> /` and `users/crossover/* -> ~/...`).
- **Redact PII with `repack-mac redact-log`** before posting logs in issue templates.
