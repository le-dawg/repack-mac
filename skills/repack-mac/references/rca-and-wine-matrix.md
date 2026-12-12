# Root Cause Analysis & MECE `WINEDLLOVERRIDES` Matrix

Deep technical reference for why Windows repacks (especially FitGirl / Inno Setup + FreeArc) fail on Apple Silicon macOS and how `repack-mac` resolves each failure mode.

## 1. Engine Comparison & Crash Root Causes

### RCA #1: 32-bit Chiptune Music Crash in GPTK 3.0-3 (`virtual.c:1032`)
- **Symptom**: `setup.exe` aborts ~10 ms after creating its temp directory with an assertion in `ntdll.so` (`alloc_pages_vprot` at `virtual.c:1032`).
- **Cause**: GPTK's Wine 7.7 asserts `((addr + size + 0xfff) >> 12) <= (pages_vprot_size << 20)` (8 TiB / 43-bit Windows virtual address ceiling). Under 32on64 on Apple Silicon macOS, FitGirl's 32-bit `BASS.dll` chiptune player initializes `mmdevapi.dll` -> `winecoreaudio.drv` -> `dsound.dll`, mapping a 47-bit macOS pointer (e.g., `0x6856_dfd5_0000`) and tripping the assertion.
- **Proof**: 64-bit `rundll32.exe winmm.dll,PlaySoundA` exits `0` under the same `wine64` binary.
- **Fix**: Disable `winecoreaudio.drv=;dsound=;mmdevapi=` **only** during `setup.exe` (`run_installer`), keeping audio enabled for 64-bit gameplay.

### RCA #2: Wine-Staging 11.x PE-WoW64 Stack Overflow (`c00000fd`)
- **Symptom**: `wine-staging-11.21-osx64` crashes immediately in `virtual_setup_exception` (`code=c00000fd`, stack overflow) even with audio, Vulkan, and `uxtheme` disabled in a clean prefix.
- **Cause**: Recursive PE-WoW64 SEH dispatch triggered by 32-bit Inno UI extensions (`wintb.dll` `ChangeWindowMessageFilterEx`, `CallbackCtrl.dll`, `botva2.dll` `WndProc` thunks).
- **Fix**: Standardize on **GPTK 3.0-3 (`wine64` 7.7 + D3DMetal)** as the primary engine for both unpacking and gameplay.

### RCA #3: Unattended `idp.dll` Downloads & Interactive Redistributables
- **Cause**: Repack `[Components]` often include `directx`, `vc_2022_x86`, and `vc_2022_x64` enabled by default (`Types: full,custom`), which trigger `idp.dll` internet downloads or interactive `dxwebsetup.exe` / `vc_redist` installers.
- **Fix**: Inspect `setup.exe` Stream 0 `[Components]` before running and pass `/COMPONENTS=<base_game_component>` (e.g. `/COMPONENTS=text`).

### RCA #4: `QuickSFV.exe` Hang Under `/VERYSILENT`
- **Cause**: Inno `[Run]` entries for `QuickSFV.exe` frequently omit `roUnchecked` (`0x08`) and `roSkipIfSilent` (`0x10`), causing the GUI hash checker to launch and block completion even under `/VERYSILENT`.
- **Fix**: Poll for and terminate `QuickSFV.exe` during unattended installation, then verify all files natively in Python against `_Redist/*.md5` (e.g., `fitgirl.md5`).

### RCA #5: `winebrowser.exe=d` False-Positive Failure in Inno Logs
- **Cause**: Disabling `winebrowser.exe=d` causes Inno's `[Run]` `ShellExec` (`http://...`) to fail with `ShellExecuteEx failed; code 126` and write `Exception message:` into `inno-*.log`, making log scanners reject an otherwise clean 100%-unpacked install.
- **Fix**: Keep `winebrowser.exe` enabled, set `HKCU\Software\Wine\WineBrowser\Browsers` (`REG_SZ`) to `/usr/bin/true` so it exits `0` silently, and ignore `ShellExec` `http(s)://` `[Run]` entries when scanning the Inno log.

### RCA #6: Live `CLS.ini` Memory Limits
- **Cause**: FreeArc decompressors (`srep`, `lollypop2`, `magic`, `magicl`, `magic2`, `magic2l`) read memory limits from `CLS.ini` created at runtime inside `drive_c/users/**/is-*.tmp/CLS.ini`.
- **Fix**: Poll `drive_c/users/**/is-*.tmp/CLS.ini` while `setup.exe` runs and patch:
  - `[srep]` -> `Memory=512m`
  - `[lollypop2]` -> `MaxMemoryUsage=1280m`
  - `[magic]`, `[magicl]`, `[magic2]`, `[magic2l]` -> `MaxMemoryUsage=1024m`
