# Native `.app` Bundle & macOS Screen Time Integration

Reference for wrapping a Wine/GPTK game so macOS `LaunchServices`, `WindowServer`, `Biome` (`App.InFocus`), and `ScreenTimeAgent` attribute foreground usage and enforce App Limits natively.

## 1. Bundle Layout (`/Applications/<Game>.app`)

```text
/Applications/<Game>.app/
└── Contents/
    ├── Info.plist
    ├── MacOS/
    │   ├── <Game>              # Universal (x86_64 + arm64) Cocoa host binary
    │   ├── wine64              # Copied from GPTK wine/bin/
    │   ├── wine64-preloader    # Copied from GPTK wine/bin/
    │   └── wineserver          # Copied from GPTK wine/bin/
    ├── Resources/
    │   └── AppIcon.icns
    └── share/
        └── wine/               # Copied from GPTK wine/share/wine/ (fonts/, nls/, wine.inf)
```

### Why Wine Binaries Must Live in `Contents/MacOS/`
- `UsageTrackingAgent` (`bundleRecordForAuditToken:error:` -> `containingBundleRecord`) and `LaunchServices` (`_LSApplicationCheckIn`) resolve the owning bundle of an `NSWindow` from the executable path of the `wine64-preloader` process that creates it.
- If `wine64-preloader` lives inside `Game Porting Toolkit.app`, foreground focus is attributed to `org.winehq.wine-devel.wine` (or an unbundled UNIX process) instead of your game's `CFBundleIdentifier`.
- Placing `wine64`, `wine64-preloader`, and `wineserver` directly inside `/Applications/<Game>.app/Contents/MacOS/` while pointing `WINEDLLPATH` and `DYLD_FALLBACK_LIBRARY_PATH` at the external GPTK `lib/` directory guarantees `containingBundleRecord` resolves to your game's bundle ID.

## 2. Cocoa Host Environment Variables

In the universal Cocoa host (`posix_spawn` on `Contents/MacOS/wine64`):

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

### Optional Screen Time Lockout Enforcement
- Observe `_lockoutEngaged` via KVO in the Cocoa host delegate.
- When engaged, gracefully terminate prefix-scoped Wine processes (`SIGTERM` -> `wineserver -k` -> `SIGKILL` to prefix-scoped `pgid`), and yield launcher focus when already running.

## 3. Lifting Out of `DH1009` & Triggering `ScreenTimeAgent` Sync

1. **`Info.plist` Keys**:
   - `<key>LSApplicationCategoryType</key><string>public.app-category.games</string>` (or `public.app-category.action-games` — `CategoriesService.xpc` reads `_kCFURLApplicationCategoriesKey` and maps all game UTIs to `DH1001` `CTCategoryIdentifierGames` instead of `DH1009` `CTCategoryIdentifierOther`).
   - `<key>NSDownloadsFolderUsageDescription</key>` if the game data lives under `~/Downloads`.
2. **Sign, Register & Flush Cache**:
   ```bash
   codesign --force --deep --sign - "/Applications/<Game>.app"
   /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "/Applications/<Game>.app"
   ```
   Post `"CTCategoriesDidChangeNotification"` via `NSDistributedNotificationCenter.defaultCenter` to flush in-memory `CTCategories` caches.
3. **Sync Without Disabling SIP or Rebooting**:
   - `killall` / `launchctl kickstart` on `ScreenTimeAgent` is blocked under SIP (`Operation not permitted`).
   - Once `App.InFocus` records foreground focus for your bundle ID, `ScreenTimeAgent` detects usage without an `STInstalledApp` row, posts `AppMonitorUsageUpdatedNotification`, and schedules `STPersistLocalAppsOperation`. (Toggling Screen Time off/on also triggers `didEnableScreenTime:` -> `startupScreenTime:` -> `STPersistLocalAppsOperation`.)
4. **Verify**:
   ```bash
   /System/Library/PrivateFrameworks/ScreenTimeCore.framework/screentimediagnose inspect --verbose
   ```
