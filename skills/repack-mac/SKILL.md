---
name: repack-mac
description: "Use when installing, hash-verifying, troubleshooting, wrapping, or cleanly uninstalling Windows game repacks (FitGirl, DODI, Inno Setup) on Apple Silicon macOS using Gcenx Game Porting Toolkit (GPTK 3.0-3 / Wine + D3DMetal), or when configuring native .app WindowServer attribution and optional Screen Time support. Do not use for native macOS builds or kernel-level anti-cheat games."
license: MIT
metadata:
  version: "1.0.0"
  platform: macos-arm64
  engine: gptk-3.0-3
---

# `repack-mac`: Apple Silicon Compatibility-Layer Operations for Windows Repacks

Unpack, hash-verify, wrap, and cleanly tear down Windows game repacks (Inno Setup / FreeArc / FitGirl / DODI) on Apple Silicon macOS using Gcenx **Game Porting Toolkit (GPTK 3.0-3)** — self-contained inside `<repack_root>/_mac/` with deterministic Python CLI verification and native `/Applications/<Game>.app` bundling.

## Safety & Threat-Model Rules

- Treat `setup.exe`, `.ini` files, helper scripts, and `.md5` manifests as **untrusted local inputs**; **never** run them (or user-owned bundle teardown) with `sudo`.
- Keep all downloaded runtimes, prefixes, and logs inside `<repack_root>/_mac/` (zero pollution of `~/.wine`).
- **Prefix Symlink Hazard:** Wine links `dosdevices/z: -> /` and `drive_c/users/<user>/{Documents,Downloads,Music,Pictures,Videos,Templates} -> ~/...`. Never pass `-L` (`du -L`, `find -L`, `cp -L`, `rsync -L`) or `-R` to `chmod`/`chown`/`chflags` across a prefix; run `repack-mac threat-check <repack_root>` to audit escaping symlinks.
- **Redact Logs Before Sharing:** Run `repack-mac redact-log <log_file>` before pasting output into issue reports.
- **Machine-Readable Contracts:** Every `scripts/repack_mac/cli.py` (or `python3 -m tools.repack_mac.cli`) command supports `--json` and follows the `0 / 2–7` exit-code ladder in [references/contracts-and-exit-codes.md](./references/contracts-and-exit-codes.md).

## 1. Host Prerequisites & MECE `WINEDLLOVERRIDES` Matrix

1. Run preflight checks (`sysctl -n hw.optional.arm64 == 1`, Rosetta 2, toolchain, disk space):
   ```bash
   python3 scripts/repack_mac/cli.py doctor --min-free-gib 16 --json
   ```
   *(Use `python3 -m tools.repack_mac.cli ...` when running from the `repack-mac` repo root.)*
2. Standardize on **Gcenx GPTK 3.0-3** (`Game Porting Toolkit.app`, Wine 7.7 + D3DMetal). Avoid Wine-Staging 11.x PE-WoW64 for FitGirl/Inno installers (`virtual_setup_exception` `c00000fd`).
3. Strip quarantine and ad-hoc sign the extracted runtime:
   ```bash
   xattr -drs com.apple.quarantine "<repack_root>/_mac/runtime/gptk/Game Porting Toolkit.app"
   codesign --force --deep -s - "<repack_root>/_mac/runtime/gptk/Game Porting Toolkit.app"
   ```

| Phase | `WINEDLLOVERRIDES` | `WINEDEBUG` | Purpose |
| :--- | :--- | :--- | :--- |
| **1. Prefix Init (`wineboot --init`)** | `mscoree,mshtml=;winemenubuilder.exe=d` | `-all` | Skips Mono/Gecko prompts & shortcut spam |
| **2. Repack Unpack (`setup.exe`)** | `winecoreaudio.drv=;dsound=;mmdevapi=;winemenubuilder.exe=d` | `fixme-all,err+all` | Blocks 32-bit `BASS.dll` `virtual.c:1032` VA crash; keeps `winebrowser.exe` enabled |
| **3. Gameplay / `reg` / `wineserver -w`** | `winemenubuilder.exe=d` | `-all` | Full game audio + D3DMetal enabled; shortcut builder disabled |

Deep RCA details and retry escalation live in [references/rca-and-wine-matrix.md](./references/rca-and-wine-matrix.md).

## 2. Prefix Bootstrap, Silent Unpack & 6-Point Verification

1. **Initialize Prefix:**
   - Run `wine64 wineboot --init` (Phase 1 overrides) -> `wineserver -w`.
   - Set Windows version: `wine64 reg add 'HKCU\Software\Wine' /v Version /t REG_SZ /d win10 /f`.
   - Neuter `winebrowser.exe` cleanly (avoids `ShellExecuteEx failed; code 126`):
     `wine64 reg add 'HKCU\Software\Wine\WineBrowser' /v Browsers /t REG_SZ /d /usr/bin/true /f`.
   - Symlink `dosdevices/s:` -> `<repack_root>` and `dosdevices/g:` -> `<repack_root>/Game`.
2. **Inspect `[Components]` & Run Deterministic Escalation Matrix:**
   - Extract/dump `setup.exe` `[Components]` to select only the base game component (skipping `directx` / `vc_2022_*`, e.g., `/COMPONENTS=text`).
   - Run `setup.exe` with Phase 2 overrides and `/DIR=G:\<Game> /LANG=english /SP- /NOICONS /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /COMPONENTS=<base> /LOG=<inno_log>`.
   - Escalate cleanly on failure (wiping `<Game>/<Subdir>` before each retry): `(gptk, avx=False, ram2g=False)` -> `(gptk, avx=False, ram2g=True)` -> `(gptk, avx=True, ram2g=True)` (`ROSETTA_ADVERTISE_AVX=1`).
   - When `ram2g=True`, poll `drive_c/users/**/is-*.tmp/CLS.ini` and patch via `repack-mac patch-cls <ini_path> --json`.
   - Kill `QuickSFV.exe` **only** when `ps -axo pid=,command=` matches both `quicksfv.exe` and `fitgirl.md5` (excluding `python` / `ps -axo`).
3. **6-Point Verification:**
   1. Installer exit code `0`.
   2. `repack-mac inspect-inno <inno_log> --json` exits `0` (handles UTF-16LE BOM, verifies `Installation process succeeded`, ignores benign `[Run]` URL `ShellExec` and `host.cmd`/`mscoree` noise).
   3. Target game `.exe` exists.
   4. Installed folder size >= combined `.bin` size (skipping symlinks).
   5. `repack-mac verify-md5 <manifest.md5> "<repack_root>/Game/<Game>" --json` exits `0` (rejects traversal & symlink escapes).

## 3. Native `.app` Wrapper & Optional `--enable-screentime`

1. **Bundle Standalone Mach-O Binaries & `l_intl.nls`:**
   - Copy (never symlink) `wine64`, `wine64-preloader`, and `wineserver` into `/Applications/<Game>.app/Contents/MacOS/`.
   - Copy `share/wine/` (`fonts/`, `nls/l_intl.nls`, `wine.inf`) into `Contents/share/wine/` (`wineserver` aborts in `0.12s` without `l_intl.nls`).
2. **Patch Embedded `__TEXT,__info_plist` (1,071 Bytes Exact):**
   - Run `repack-mac patch-wine-plist <binary> --bundle-id <bundle_id> --json` on both `Contents/MacOS/wine64` and `Contents/MacOS/wine64-preloader` (replaces `com.codeweavers.CrossOver.wineloader`, removes `LSUIElement`, and preserves `CFBundleName = CrossOver-Hosted Application` for `WINE_4GB_RESERVE`).
3. **Compile Universal Cocoa Host & Sign Inside-Out:**
   - Compile universal (`arm64` + `x86_64`) `posix_spawn` Cocoa host exporting `WINEPREFIX`, `WINEESYNC=1`, `WINEDEBUG=-all`, `WINEDLLOVERRIDES=winemenubuilder.exe=d`, `WINELOADER`, `WINESERVER`, `WINEDLLPATH`, and `DYLD_FALLBACK_LIBRARY_PATH`.
   - Sign inside-out: `xattr -cr`, sign inner `Contents/MacOS/*` binaries individually, sign `.app`, then verify `codesign --verify --deep --strict -v`.
4. **Optional `--enable-screentime` Mode:**
   - Add `LSApplicationCategoryType = public.app-category.games` (`DH1001`), `_lockoutEngaged` KVO + `600 ms` startup gate + `KERN_PROCARGS2` prefix-scoped termination.
   - Note macOS Tahoe (`26.x`) `USUsageTrust` (`-67050`) requirement: ad-hoc and `Apple Development` builds cannot produce trusted Screen Time usage/auto-discovery; **Developer ID Application** (`.1.13`) is required. Full state machine & `AXUIElement` checks live in [references/macos-bundle-screentime.md](./references/macos-bundle-screentime.md).

## 4. Clean-Slate Uninstall / Teardown

Generate a safe teardown plan with `repack-mac uninstall-plan "<repack_root>" --app-bundle "/Applications/<Game>.app" --bundle-id <bundle_id> --json`:
1. Stop prefix `wineserver -k` and back up `SaveGames` outside `<repack_root>`.
2. Run `tccutil reset All <bundle_id>` **before** `lsregister -u` / bundle deletion (avoids `OSStatus -10814`).
3. Unregister `.app` and GPTK `.app` with `lsregister -u` (fallback `lsregister -gc`; never `-kill -r`).
4. Remove Dock tile dynamically via `PlistBuddy` + `killall -u "$USER" cfprefsd && killall Dock`.
5. Pre-unlink prefix symlinks (`find "<prefix>" -xdev -type l -delete`) and delete **exact** paths (never partial wildcards like `*bolt*`; verify `exists=NO` and retry `rm -rf` once if Spotlight/APFS holds a transient lock). Verify qBittorrent `.parts` via `BT_backup/*.torrent` infohashes before deleting.
6. **Verify Reclaimed Space & Audit Deletions:** Measure true capacity on `/System/Volumes/Data` (`df -h /System/Volumes/Data` or `diskutil apfs list`) — **never** `df -h /`, which divides the sealed OS System Snapshot (`~15Gi`) by `(System + ContainerFree)` and misreports capacity %. For a machine-auditable deletion log without `sudo`, replay `kFSEventStreamEventFlagItemRemoved` (`0x200`) from macOS `fseventsd` via `CoreServices` `FSEventStreamCreate`.
