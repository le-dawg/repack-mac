# Native `.app` Bundle & Optional `--enable-screentime` Module

Reference for wrapping a Wine/GPTK game into `/Applications/<Game>.app` with accurate WindowServer / LaunchServices attribution, plus the optional `--enable-screentime` enforcement module and macOS Tahoe (`26.x`) trust constraints.

## 1. Core Native `.app` Bundle Layout (`/Applications/<Game>.app`)

```text
/Applications/<Game>.app/
└── Contents/
    ├── Info.plist
    ├── MacOS/
    │   ├── <Game>              # Universal (x86_64 + arm64) Cocoa posix_spawn host
    │   ├── wine64              # Standalone Mach-O copy from GPTK (NEVER symlink) + patched __info_plist
    │   ├── wine64-preloader    # Standalone Mach-O copy from GPTK (NEVER symlink) + patched __info_plist
    │   └── wineserver          # Standalone Mach-O copy from GPTK (NEVER symlink)
    ├── Resources/
    │   └── AppIcon.icns
    └── share/
        └── wine/               # Copied from GPTK wine/share/wine/ (fonts/, nls/l_intl.nls, wine.inf)
```

### Critical Bundle Invariants
1. **Never symlink `Contents/MacOS/{wine64,wine64-preloader,wineserver}`:** Symlinks resolve LaunchServices birth identity back to `Game Porting Toolkit.app` (`org.winehq.wine-devel.wine`) and fail strict deep signing. Copy real Mach-O binaries.
2. **Mandatory `Contents/share/wine/nls/l_intl.nls`:** `wineserver` resolves `../share/wine/nls/` relative to its own executable path; without `l_intl.nls`, `wineserver` aborts in `0.12s` (`wineserver: failed to load l_intl.nls`).
3. **Mandatory 1,071-Byte `__TEXT,__info_plist` Patch (`repack-mac patch-wine-plist`):**
   - GPTK's `wine64` (offset `7037..8108`) and `wine64-preloader` (offset `6544..7615`) embed a 1,071-byte CrossOver `__TEXT,__info_plist` declaring `CFBundleIdentifier = com.codeweavers.CrossOver.wineloader` and `LSUIElement = 1`.
   - Patch in-place (preserving exact 1,071-byte XML length):
     - Replace `com.codeweavers.CrossOver.wineloader` with `<bundle_id>` padded inside `<!-- CrossOver Hack 10913 ... -->`.
     - Replace `<key>LSUIElement</key>\n    <string>1</string>` with `<!-- LSUIElement removed for Screen Time  -->`.
     - **Keep `<key>CFBundleName</key>\n    <string>CrossOver-Hosted Application</string><!-- CrossOver Hack 10913 -->` untouched** so `wine64` `_main` preserves `WINE_4GB_RESERVE`.
4. **Inside-Out Code Signing Order:**
   ```bash
   xattr -cr "/Applications/<Game>.app"
   codesign --force --sign - "/Applications/<Game>.app/Contents/MacOS/wine64"
   codesign --force --sign - "/Applications/<Game>.app/Contents/MacOS/wine64-preloader"
   codesign --force --sign - "/Applications/<Game>.app/Contents/MacOS/wineserver"
   codesign --force --sign - "/Applications/<Game>.app/Contents/MacOS/<Game>"
   codesign --force --sign - "/Applications/<Game>.app"
   codesign --verify --deep --strict -v "/Applications/<Game>.app"
   ```

## 2. Cocoa `posix_spawn` Host Environment & State Machine

Essential Wine environment exports in the universal (`arm64` + `x86_64`) Cocoa host (`clang -arch arm64 -arch x86_64 -fobjc-arc -framework Cocoa`):

```objc
env[@"WINEPREFIX"] = winePrefixPath;
env[@"WINEESYNC"] = @"1";
env[@"WINEDEBUG"] = @"-all";
env[@"WINEDLLOVERRIDES"] = @"winemenubuilder.exe=d";
env[@"MTL_HUD_ENABLED"] = env[@"MTL_HUD_ENABLED"] ?: @"0";
env[@"WINEDLLPATH"] = [gptkWine stringByAppendingPathComponent:@"lib/wine"];
env[@"WINELOADER"] = [macosDir stringByAppendingPathComponent:@"wine64"];
env[@"WINESERVER"] = [macosDir stringByAppendingPathComponent:@"wineserver"];
env[@"DYLD_FALLBACK_LIBRARY_PATH"] = [NSString stringWithFormat:@"%@:%@:/usr/lib",
    [gptkWine stringByAppendingPathComponent:@"lib"],
    [gptkWine stringByAppendingPathComponent:@"lib/external"]];
```

- Strip `-psn_*` LaunchServices args before forwarding arguments to the Windows `.exe`.
- Set working directory via `posix_spawn_file_actions_addchdir_np` (with `posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETPGROUP)` so Wine lives in its own process group).

---

## 3. Optional `--enable-screentime` Module (macOS Tahoe `26.x`)

Use this section **only** when Screen Time App Limits attribution and lockout enforcement are explicitly requested.

### Cocoa Host Lockout State Machine
1. Initialize `NSApplicationActivationPolicyRegular` and create a real titled `NSWindow` so `AppKit(LockoutUI)` can attach `STBlockingRemoteViewController` when `SLSScreenTimeSuppressWindows` fires.
2. Observe `[NSApplication sharedApplication]` key path `@"_lockoutEngaged"` via KVO (`NSKeyValueObservingOptionInitial | NSKeyValueObservingOptionNew`), wrapped in `@try`/`@catch`.
3. **600 ms Startup Gate:** Wait `600 ms` after `applicationDidFinishLaunching:` before spawning Wine so initial `_lockoutEngaged` arrives first.
4. **Window Yield / Restore:** Order the launcher window out `~800 ms` after spawning Wine while unlocked; restore it on lockout or Dock reopen (`applicationShouldHandleReopen:`).
5. **Mid-Game Lockout (`NO -> YES`) & Unlock Relaunch (`YES -> NO`):** Track `launchGeneration`; on lockout, run `Contents/MacOS/wineserver -k`, send `SIGTERM` to `-winePid` plus prefix-scoped processes verified via `proc_pidinfo` + `sysctl KERN_PROCARGS2` (`WINEPREFIX=<prefix>`), and escalate to `SIGKILL` after `1.0 s`.
6. **Quit Lifecycle:** Return `NO` from `applicationShouldTerminateAfterLastWindowClosed:` while `wineRunning || lockoutEngaged`, and use `NSTerminateLater` in `applicationShouldTerminate:` to stop the prefix cleanly before exit.

### Category Lifting & macOS Tahoe `USUsageTrust` (`-67050`) Reality
- Set `<key>LSApplicationCategoryType</key><string>public.app-category.games</string>` (maps `CTCategories` from `DH1009` to `DH1001`) and `<key>NSDownloadsFolderUsageDescription</key>` if game data resides in `~/Downloads`.
- **Trusted Signing Boundary on macOS 26.x (`USUsageTrust`):**
  - `UsageTracking.framework` `+[USUsageTrust validateTrustForSecTask:]` rejects **both ad-hoc (`codesign -s -`) and local `Apple Development` signatures** with `errSecCSReqFailed` (`-67050` in `ContextStoreAgent`), tagging `ScreenTime.AppUsage` as `isUsageTrusted=NO`.
  - A **Developer ID Application** (`field.1.2.840.113635.100.6.1.13`) or App Store signature is required for trusted usage attribution and automatic `AppMonitorUsageUpdatedNotification` -> `STPersistLocalAppsOperation` discovery.
- **SIP & XPC Boundaries:**
  - `launchctl kickstart -k gui/$UID/com.apple.ScreenTimeAgent` fails under SIP (`rc=150`).
  - Unentitled XPC to `com.apple.ScreenTimeAgent.*` is rejected (`com.apple.private.screen-time` required).
  - `notifyutil -p com.apple.language.changed` triggers `exit_when_clean`, which stalls if `STRollupUsageOperation` `os_transaction` objects remain open.
  - `lsregister -f` and `cp` do **not** emit `LSApplicationWorkspace` `applicationsDidInstall:`.

### Verification Recipes (Replace `STUsageDetailItem`-Only Checks)
- **Fast LaunchServices Check (~2s vs ~90s):** `lsregister -dump Bundle` (verify single foreground entry, no stale duplicates; unregister with `lsregister -u` and `lsregister -gc` fallback — never `-kill -r`).
- **Usage Trust Check:** `/usr/bin/log show --last 10m --predicate 'process == "ContextStoreAgent"'` — confirm absence of `-67050`.
- **Persistence & Picker Check:** Verify `STPersistLocalAppsOperation` (`Persisting app: <bundle_id>`) in `/usr/bin/log` and inspect System Settings -> Screen Time -> App Limits `AXOutline` via `AXUIElement` (using `Chess` as positive control; note `STUsageDetailItem` resolves in-memory even when `STInstalledApp` has 0 rows).
