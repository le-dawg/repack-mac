---
name: repack-mac
description: >-
  Install, verify, and wrap Windows game repacks (FitGirl, DODI, Inno Setup)
  on Apple Silicon macOS using Apple Game Porting Toolkit (GPTK / Wine +
  D3DMetal) with native .app WindowServer/Biome attribution and Screen Time
  support. Use when unpacking a Windows repack on macOS, debugging 32-bit
  installer crashes, wrapping a Wine game into /Applications/*.app, or fixing
  macOS WindowServer/Screen Time tracking for Wine bundles. Do not use for
  native macOS builds or games requiring kernel-level anti-cheat.
license: MIT
metadata:
  version: "1.0.0"
  platform: macos-arm64
  engine: gptk-3.0-3
---

# `repack-mac`: Windows Repacks on Apple Silicon macOS

Unpack, hash-verify, and wrap Windows game repacks (Inno Setup / FreeArc / FitGirl / DODI) on Apple Silicon macOS using Gcenx **Game Porting Toolkit (GPTK 3.0-3)** — self-contained inside a portable `_mac/` folder with a native `.app` launcher.

## Safety & Scope Rules

- Treat all downloaded `setup.exe` installers, `.ini` configs, and third-party scripts as **untrusted local inputs**; never execute them with `sudo`.
- Keep all downloaded runtimes, prefixes, and logs strictly scoped inside `<repack_root>/_mac/` (portable, zero pollution of `~/.wine` or system directories).
- Never disable SIP or use kernel-level anti-cheat workarounds.

## 1. Host, Runtime & MECE `WINEDLLOVERRIDES` Matrix

### Prerequisites
1. Verify **Apple Silicon** (`sysctl -n hw.optional.arm64` == `1`) and **Rosetta 2** (`/usr/bin/arch -x86_64 /usr/bin/true`).
2. Use **Gcenx Game Porting Toolkit 3.0-3** (`Game Porting Toolkit.app`, Wine 7.7 + D3DMetal). Avoid Wine-Staging 11.x PE-WoW64 for Inno/FitGirl installers (crashes in `virtual_setup_exception` `c00000fd` even with audio, Vulkan, and `uxtheme` disabled).
3. Strip quarantine and ad-hoc sign the extracted runtime:
   ```bash
   xattr -drs com.apple.quarantine "<repack_root>/_mac/runtime/gptk/Game Porting Toolkit.app"
   codesign --force --deep -s - "<repack_root>/_mac/runtime/gptk/Game Porting Toolkit.app"
   ```

### MECE `WINEDLLOVERRIDES` by Lifecycle Phase

| Phase | `WINEDLLOVERRIDES` | `WINEDEBUG` | Why |
| :--- | :--- | :--- | :--- |
| **1. Prefix Init (`wineboot --init`)** | `mscoree,mshtml=;winemenubuilder.exe=d` | `-all` | Skips Mono/Gecko download prompts & desktop shortcut spam |
| **2. Repack Unpack (`setup.exe`)** | `winecoreaudio.drv=;dsound=;mmdevapi=;winemenubuilder.exe=d` | `fixme-all,err+all` | Blocks 32-bit `BASS.dll` chiptune `virtual.c:1032` VA crash while logging Wine errors; **never** set `winebrowser.exe=d` |
| **3. Gameplay / `reg` / `wineserver -w`** | `winemenubuilder.exe=d` | `-all` | Full game audio + D3DMetal enabled; shortcut builder disabled |

For deep RCA details on each crash and override, read [references/rca-and-wine-matrix.md](./references/rca-and-wine-matrix.md).

## 2. Prefix Bootstrap & Silent Repack Unpack

1. **Initialize Prefix**:
   - Run `wine64 wineboot --init` with Phase 1 overrides, then `wineserver -w`.
   - Set Windows version to `win10` (`HKCU\Software\Wine\Version` = `win10`).
   - Map `dosdevices/` symlinks: `s:` -> `<repack_root>` (where `setup.exe` + `.bin` parts live), `g:` -> `<repack_root>/Game`.
2. **Neuter `winebrowser.exe` Without `=d` (Prevents False-Positive Log Errors)**:
   - Setting `winebrowser.exe=d` causes Inno `[Run]` `ShellExec` `http(s)://` entries to fail (`ShellExecuteEx failed; code 126`) and write `Exception message:` into the Inno log.
   - Instead, point Wine's browser registry key to `/usr/bin/true`:
     ```bash
     wine64 reg add 'HKCU\Software\Wine\WineBrowser' /v Browsers /t REG_SZ /d /usr/bin/true /f
     ```
3. **Inspect `[Components]` & Run Unattended `setup.exe`**:
   - Inspect `setup.exe` Stream 0 / `[Components]` (e.g., via `innoextract` or Inno stream dump) to select only the base game component and skip `directx` / `vc_2022_*` interactive redistributables (e.g., `/COMPONENTS=text` on Boltgun).
   - Launch `setup.exe` with Phase 2 overrides and:
     `/DIR=G:\<Game> /LANG=english /SP- /NOICONS /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /COMPONENTS=<base_component> /LOG=<inno_log>`
4. **Live `CLS.ini` 2 GB Cap & `QuickSFV.exe` Killer**:
   - While `setup.exe` runs, poll `drive_c/users/**/is-*.tmp/CLS.ini` and patch memory caps in-place (`[srep]` `Memory=512m`, `[lollypop2]` `MaxMemoryUsage=1280m`, `[magic*]` `MaxMemoryUsage=1024m`).
   - Poll and kill `QuickSFV.exe` if `[Run]` spawns its GUI (`roSkipIfSilent` omitted).
   - If decompression/execution needs AVX, retry with `ROSETTA_ADVERTISE_AVX=1`.
5. **6-Point Post-Unpack Verification**:
   1. Installer exit code `0`.
   2. Inno log contains `Installation process succeeded`.
   3. Section-aware Inno log scan finds no real errors (ignoring `ShellExec` `http(s)://` `[Run]` lines).
   4. Target game `.exe` exists.
   5. Installed folder size >= combined `.bin` archive size.
   6. Verify all files natively in Python against `_Redist/*.md5` (e.g., `fitgirl.md5`), then reclaim unused download/temp artifacts.

## 3. Native `.app` Wrapper & Screen Time Integration

A shell stub running `open "Play <Game>.command"` breaks WindowServer, Biome (`App.InFocus`), and macOS Screen Time attribution because the active window belongs to Terminal or `org.winehq.wine-devel.wine`.

1. **Bundle Wine Loaders Inside `/Applications/<Game>.app`**:
   - Copy `wine64`, `wine64-preloader`, and `wineserver` into `Contents/MacOS/`.
   - Copy `share/wine/` (`fonts/`, `nls/`, `wine.inf`) into `Contents/share/wine/`.
   - Compile a universal (`x86_64` + `arm64`) Cocoa host binary (`Contents/MacOS/<App>`) that spawns `Contents/MacOS/wine64` via `posix_spawn` with:
     - `WINELOADER=<App>/Contents/MacOS/wine64`, `WINESERVER=<App>/Contents/MacOS/wineserver`
     - `WINEDLLPATH=<GPTK>/Contents/Resources/wine/lib/wine`
     - `DYLD_FALLBACK_LIBRARY_PATH=<GPTK>/Contents/Resources/wine/lib:<GPTK>/Contents/Resources/wine/lib/external:/usr/lib`
     - Phase 3 `WINEDLLOVERRIDES="winemenubuilder.exe=d"` and `WINEDEBUG=-all`
2. **Lift Out of `DH1009` & Sync Screen Time**:
   - Set `<key>LSApplicationCategoryType</key><string>public.app-category.games</string>` (maps to `DH1001`) and `NSDownloadsFolderUsageDescription` in `Contents/Info.plist`.
   - Ad-hoc sign (`codesign --force --deep --sign -`), run `lsregister -f`, and post `CTCategoriesDidChangeNotification`.
   - Verify `STInstalledApp` persistence via `/System/Library/PrivateFrameworks/ScreenTimeCore.framework/screentimediagnose inspect --verbose`.

For full `.app` bundle layout, `Info.plist` keys, and Screen Time internals, read [references/macos-bundle-screentime.md](./references/macos-bundle-screentime.md).
