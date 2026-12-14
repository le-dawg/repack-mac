# Root Cause Analysis, Retry Matrix & Teardown Reference

Deep technical reference for why Windows repacks (FitGirl / Inno Setup + FreeArc) fail on Apple Silicon macOS, how `repack-mac` resolves each failure mode, and how to tear down cleanly.

## 1. Engine Comparison & Crash Root Causes

### RCA #1: 32-bit Chiptune Music Crash in GPTK 3.0-3 (`virtual.c:1032`)
- **Symptom:** `setup.exe` aborts ~10 ms after creating its temp directory with an assertion in `ntdll.so` (`alloc_pages_vprot` at `virtual.c:1032`).
- **Cause:** GPTK's Wine 7.7 asserts `((addr + size + 0xfff) >> 12) <= (pages_vprot_size << 20)` (8 TiB / 43-bit Windows virtual address ceiling). Under 32on64 on Apple Silicon macOS, FitGirl's 32-bit `BASS.dll` chiptune player initializes `mmdevapi.dll` -> `winecoreaudio.drv` -> `dsound.dll`, mapping a 47-bit macOS pointer (`0x6856_dfd5_0000`) and tripping the assertion.
- **Proof:** 64-bit `rundll32.exe winmm.dll,PlaySoundA` exits `0` under the same `wine64` binary.
- **Fix:** Disable `winecoreaudio.drv=;dsound=;mmdevapi=` **only** during `setup.exe` (Phase 2), keeping full audio enabled for 64-bit gameplay (Phase 3).

### RCA #2: Wine-Staging 11.x PE-WoW64 Stack Overflow (`c00000fd`)
- **Symptom:** `wine-staging-11.21-osx64` crashes immediately in `virtual_setup_exception` (`code=c00000fd`, stack overflow) even with audio, Vulkan, and `uxtheme` disabled in a clean prefix.
- **Cause:** Recursive PE-WoW64 SEH dispatch triggered by 32-bit Inno UI extensions (`wintb.dll` `ChangeWindowMessageFilterEx`, `CallbackCtrl.dll`, `botva2.dll` `WndProc` thunks).
- **Fix:** Standardize on **Gcenx GPTK 3.0-3 (`wine64` 7.7 + D3DMetal)** as the primary engine for both unpacking and gameplay.

### RCA #3: Unattended `idp.dll` Downloads & Interactive Redistributables
- **Cause:** Repack `[Components]` often include `directx`, `vc_2022_x86`, and `vc_2022_x64` enabled by default (`Types: full,custom`), triggering `idp.dll` downloads or interactive installers.
- **Fix:** Inspect `setup.exe` Stream 0 `[Components]` before running and pass `/COMPONENTS=<base_game_component>` (e.g., `/COMPONENTS=text`).

### RCA #4: `QuickSFV.exe` Hang Under `/VERYSILENT`
- **Cause:** Inno `[Run]` entries for `QuickSFV.exe` frequently omit `roUnchecked` (`0x08`) and `roSkipIfSilent` (`0x10`), causing the GUI hash checker to launch and block completion.
- **Fix:** Poll `ps -axo pid=,command=` and terminate **only** processes whose lowercased command contains both `quicksfv.exe` and `fitgirl.md5` (excluding `python` and `ps -axo`), then run `repack-mac verify-md5`.

### RCA #5: `winebrowser.exe=d` False-Positive Inno Log Errors & UTF-16 Encoding
- **Cause:** Disabling `winebrowser.exe=d` causes Inno's `[Run]` `ShellExec` (`http(s)://...`) to fail with `ShellExecuteEx failed; code 126` and write `Exception message:` into `inno-*.log`. Additionally, Inno Setup logs frequently emit **UTF-16LE** (`b"\x00"` in the first 200 bytes) which naive UTF-8 scanners misread.
- **Benign FitGirl `host.cmd` noise:** FitGirl installers run `cmd.exe /c "...\host.cmd"` ("Applying redirection rules for fake FitGirl sites..."), emitting harmless `mscoree:LoadLibraryShim` errors and mutating only the Wine prefix's virtual `hosts` file.
- **Fix:**
  1. Keep `winebrowser.exe` enabled and neuter it via `wine64 reg add 'HKCU\Software\Wine\WineBrowser' /v Browsers /t REG_SZ /d /usr/bin/true /f`.
  2. Use `wine64 reg add 'HKCU\Software\Wine' /v Version /t REG_SZ /d win10 /f` (`Version` is a value under `HKCU\Software\Wine`, not a subkey).
  3. Parse logs via `repack-mac inspect-inno` (handles UTF-16 BOM/null-byte detection, ignores `ShellExec` `http(s)://` `[Run]` errors and `host.cmd`/`mscoree` noise).

### RCA #6: Deterministic `CLS.ini` & AVX Escalation Ladder
- **Cause:** FreeArc decompressors (`srep`, `lollypop2`, `magic`, `magicl`, `magic2`, `magic2l`) read memory limits from `drive_c/users/**/is-*.tmp/CLS.ini` at runtime.
- **Escalation Matrix:** Always wipe `<Game>/<Subdir>` before retrying:
  1. `(gptk, avx=False, ram2g=False)`
  2. `(gptk, avx=False, ram2g=True)` — poll & patch `CLS.ini` via `repack-mac patch-cls` (preserves CRLF `\r\n`, appends missing sections: `[srep] Memory=512m`, `[lollypop2] MaxMemoryUsage=1280m`, `[magic*] MaxMemoryUsage=1024m`)
  3. `(gptk, avx=True, ram2g=True)` — add `ROSETTA_ADVERTISE_AVX=1`
- **Host Check:** Always check `/usr/sbin/sysctl -n hw.optional.arm64 == 1` instead of `platform.machine()` (which reports `x86_64` under Rosetta).

---

## 2. Clean-Slate Uninstall & Prefix Symlink Safety

Wine prefixes create symlinks in `drive_c/users/<user>/` (`Documents`, `Downloads`, `Music`, `Pictures`, `Videos`, `Templates -> /Users/<name>`) and `dosdevices/` (`z: -> /`, `d: -> /private/var/...`).

1. **Pre-unlink prefix symlinks:** Run `find "<prefix>" -xdev -type l -delete` before `rm -rf`. Never pass `-L` (`du -L`, `find -L`, `cp -L`, `rsync -L`) or `-R` on `chmod`/`chown`/`chflags` across a prefix.
2. **Preserve player saves:** Copy `drive_c/users/crossover/AppData/Local/<Game>/Saved/SaveGames/` outside `<repack_root>` before prefix deletion.
3. **Strict teardown order (prevents `tccutil` `OSStatus -10814`):**
   1. Terminate prefix-scoped `wineserver -k`.
   2. `tccutil reset All <bundle_id>` **while the `.app` is still registered**.
   3. `lsregister -u "/Applications/<Game>.app"` and `lsregister -u "<repack_root>/_mac/runtime/gptk/Game Porting Toolkit.app"` (fallback `lsregister -gc`; **never** `-kill -r`).
   4. Back up `~/Library/Preferences/com.apple.dock.plist`, locate `:persistent-apps:<idx>` dynamically by `bundle-identifier`, delete with `/usr/libexec/PlistBuddy`, and run `killall -u "$USER" cfprefsd && killall Dock`.
   5. Delete exact paths (never partial wildcards like `*bolt*` that collide with unrelated apps like `BoltAI 2.app`).
   6. Verify `exists=NO` and retry `rm -rf` once if macOS Spotlight/APFS holds a transient `Directory not empty` lock on multi-GB Unreal trees.
4. **qBittorrent `.parts` attribution:** Verify hidden `.parts` files against `~/Library/Application Support/qBittorrent/BT_backup/<infohash>.torrent` before deleting; directory mtime proximity is not proof of ownership.
5. **APFS Volume Group Capacity & `fseventsd` Deletion Audit:**
   - **Never rely on `df -h /`:** On macOS APFS volume groups, `/` is the sealed read-only System Snapshot (`~15 GiB`), so `df -h /` computes `Used / (Used + Available)` against the OS snapshot rather than `/System/Volumes/Data` (e.g., showing `67% -> 46%` even when the container is `98%+` full). Always inspect `df -h /System/Volumes/Data`, `diskutil apfs list`, or `repack-mac doctor --json`.
   - **Machine-auditable deletion trail:** APFS uses Copy-on-Write checkpoints (no user-readable HFS+ `/.journal`), and `/System/Volumes/Data/.fseventsd` + `/var/audit` are `root:wheel` `0700`. As a non-root user, replay historical `kFSEventStreamEventFlagItemRemoved` (`0x200`) records directly from `fseventsd` via `CoreServices` `FSEventStreamCreate` (`FSEventsGetLastEventIdForDeviceBeforeTime`) to produce an exact JSONL audit log and confirm zero collateral removals on excluded paths.
