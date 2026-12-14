# Security Policy & Untrusted Input Threat Model

## Clean-Room & Scope Guarantees

`repack-mac` ships **zero** copyrighted game assets, third-party installers, torrent links, or binary Wine redistributables. All runtime operations are strictly scoped to `<repack_root>/_mac/` and the target `/Applications/<Game>.app` bundle.

## Untrusted Installer Threat Model

Downloaded Windows installers (`setup.exe`), helper scripts, `CLS.ini` configs, and `.md5` checksum manifests are **untrusted local inputs**:

1. **No Privilege Escalation:** Never execute `setup.exe`, Wine binaries, or uninstallers with `sudo`.
2. **Path Traversal Rejection:** `repack-mac verify-md5` normalizes Windows backslashes and rejects any manifest entry containing `..`, leading `/`, drive prefixes (`C:\`), or symlink components (`ExitCode.ERR_INPUT_UNTRUSTED = 3`).
3. **Symlink Escape Prevention:** Wine prefixes create symlinks inside `drive_c/users/<user>/` (`Documents`, `Downloads`, `Music`, `Pictures`, `Videos`, `Templates -> ~`) and `dosdevices/z: -> /`.
   - `repack-mac threat-check` enumerates symlinks escaping `<repack_root>`.
   - Never pass `-L` (`du -L`, `find -L`, `cp -L`, `rsync -L`) or `-R` on `chmod`/`chown`/`chflags` across a Wine prefix.
   - Clean-slate teardown **must** run `find "<prefix>" -xdev -type l -delete` before `rm -rf`.
4. **Log PII Redaction:** Before sharing logs or opening compatibility issues, run `repack-mac redact-log <file>` to strip `/Users/<username>` and `C:\users\<username>` paths.
5. **qBittorrent `.parts` Safety:** Never infer ownership of `.parts` files by directory proximity or modification time; verify torrent infohashes against `BT_backup/*.torrent` before deletion. Never use partial wildcard globs such as `*bolt*` in `/Applications` or `~/Library`.

## Reporting a Vulnerability

If you discover a path-traversal bypass, symlink-following bug, or unsafe shell command in `repack-mac`, please open a GitHub issue with reproduction steps and redacted CLI JSON output (or contact the maintainer privately if sensitive).
