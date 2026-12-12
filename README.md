<div align="center">

# repack-mac

**Install, hash-verify, and run Windows game repacks on Apple Silicon macOS — zero Wine-Staging crashes, full MD5 checks, native `.app` wrapper, and working Screen Time / WindowServer attribution.**

[![skills.sh](https://img.shields.io/badge/skills.sh-le--dawg%2Frepack--mac-111111?style=for-the-badge)](https://skills.sh)
[![Platform](https://img.shields.io/badge/macOS-Apple%20Silicon%20%2B%20Rosetta%202-000000?style=for-the-badge&logo=apple)](https://github.com/le-dawg/repack-mac)
[![Engine](https://img.shields.io/badge/Engine-GPTK%203.0--3%20%2B%20D3DMetal-0A7ACA?style=for-the-badge)](https://github.com/Gcenx/game-porting-toolkit)
[![License: MIT](https://img.shields.io/badge/License-MIT-2ea44f?style=for-the-badge)](./LICENSE)

[For Humans](#for-humans) • [For Agents](#for-agents) • [Quick Install](#quick-install) • [Why Repacks Break](#why-repacks-break-on-apple-silicon) • [WINEDLLOVERRIDES Matrix](#winedlloverrides-lifecycle-matrix) • [How It Works](#how-it-works)

</div>

---

Running FitGirl, DODI, and Inno Setup Windows repacks on Apple Silicon normally turns into a graveyard of 10-millisecond crashes, stuck `QuickSFV.exe` windows, false-positive Inno log errors, and unattributed `wine64-preloader` processes that macOS treats as invisible UNIX binaries.

`repack-mac` gives your coding agent the exact battle-tested playbook—proven end-to-end on Apple Silicon (`macOS Tahoe` / `GPTK 3.0-3`)—to unpack repacks cleanly inside a self-contained `_mac/` folder, verify every MD5 hash natively, and wrap the game into `/Applications/<Game>.app`.

> **Clean-room tooling only:** This repository contains zero copyrighted game files, binaries, or warez links. You bring your own local installer/repack files.

---

## Why Repacks Break on Apple Silicon

| Failure Mode | What Normally Happens | How `repack-mac` Solves It |
| :--- | :--- | :--- |
| **32-bit Installer Chiptune Crash** | `setup.exe` aborts ~10 ms after start (`ntdll.so` `virtual.c:1032 alloc_pages_vprot` 8 TiB VA ceiling from 32-bit `BASS.dll`) | Scopes `winecoreaudio.drv=;dsound=;mmdevapi=` **only** to `setup.exe`, keeping full audio enabled for 64-bit gameplay |
| **Wine-Staging 11.x WoW64 Crash** | `wine-staging-11.x` PE-WoW64 hits `virtual_setup_exception` (`c00000fd` stack overflow in `wintb.dll` / `botva2.dll`) | Pins **Gcenx GPTK 3.0-3** (`wine64` 7.7 + D3DMetal) as the primary engine for both unpacking and play |
| **`winebrowser.exe=d` False Error** | Disabling `winebrowser.exe` makes `[Run]` `ShellExec` `http://...` fail with `code 126` and write `Exception message:` to the Inno log | Keeps `winebrowser.exe` active, points `HKCU\Software\Wine\WineBrowser\Browsers` to `/usr/bin/true`, and ignores URL `[Run]` lines |
| **`QuickSFV.exe` Silent Hang** | Inno `[Run]` launches QuickSFV's GUI even under `/VERYSILENT` (`roSkipIfSilent` missing) and hangs forever | Kills `QuickSFV.exe` automatically and runs a native Python MD5 check against `_Redist/*.md5` |
| **FreeArc OOM During Unpack** | `srep`, `lollypop2`, or `magic` blows past Rosetta/Wine memory limits mid-unpack | Live-polls `drive_c/users/**/is-*.tmp/CLS.ini` and caps `Memory`/`MaxMemoryUsage` in-place (+ `ROSETTA_ADVERTISE_AVX=1` retry) |
| **Broken `.app` & Screen Time** | `open "Play.command"` attributes the window to Terminal or `org.winehq.wine-devel.wine`; app stuck in `DH1009` | Hosts `wine64`, `wine64-preloader`, `wineserver`, and `share/wine/` inside `<Game>.app` with a Cocoa `posix_spawn` host + `LSApplicationCategoryType` (`DH1001`) |

---

## For Humans

Paste either prompt into your coding agent once `repack-mac` is installed:

```text
Unpack and wrap the Windows repack in ~/Downloads/Media/<GameFolder> using repack-mac.
Keep everything portable inside _mac/, verify all MD5 hashes, and build /Applications/<Game>.app.
```

```text
Debug why setup.exe in <GameFolder> is crashing under Wine/GPTK and fix it using repack-mac.
```

### Prerequisites
- **Apple Silicon Mac** (`arm64`) with **Rosetta 2** installed (`softwareupdate --install-rosetta`)
- **Python 3.10+** (or `uv`) and **Xcode Command Line Tools** (`clang`, `codesign`) if building a native `.app` Cocoa host

---

## For Agents

> To install this skill, give your agent this `README.md` and ask it to install `repack-mac`, or use the one-liners below.

`repack-mac` follows the [Agent Skills specification](https://agentskills.io) with three-stage progressive disclosure:
1. **Discovery**: `skills/repack-mac/SKILL.md` frontmatter (`name`, `description`).
2. **Activation**: Concise runbook in [`skills/repack-mac/SKILL.md`](./skills/repack-mac/SKILL.md).
3. **Deep Reference (on demand)**:
   - [`skills/repack-mac/references/rca-and-wine-matrix.md`](./skills/repack-mac/references/rca-and-wine-matrix.md) — Binary-level RCAs (`virtual.c:1032`, `c00000fd`, `ShellExecuteEx 126`, `CLS.ini` patching).
   - [`skills/repack-mac/references/macos-bundle-screentime.md`](./skills/repack-mac/references/macos-bundle-screentime.md) — Native `.app` layout, Cocoa `posix_spawn` host env, `CTCategories` (`DH1009` -> `DH1001`), and `ScreenTimeAgent` sync.

---

## Quick Install

### Option 1: Universal Agent Skills CLI (Recommended)
```bash
npx skills add le-dawg/repack-mac -g
```

### Option 2: Direct `git clone` per Agent Host
```bash
# Antigravity / Gemini CLI
git clone https://github.com/le-dawg/repack-mac.git /tmp/repack-mac && \
  cp -R /tmp/repack-mac/skills/repack-mac ~/.gemini/config/skills/repack-mac

# Claude Code
git clone https://github.com/le-dawg/repack-mac.git /tmp/repack-mac && \
  cp -R /tmp/repack-mac/skills/repack-mac ~/.claude/skills/repack-mac

# Universal .agents discovery (Cursor, Codex, Zed, Amp)
git clone https://github.com/le-dawg/repack-mac.git /tmp/repack-mac && \
  cp -R /tmp/repack-mac/skills/repack-mac ~/.agents/skills/repack-mac
```

### Supported Agents

| Agent / IDE | Install Route | Discovery Path |
| :--- | :--- | :--- |
| **Claude Code** | `npx skills add` or `cp` | `~/.claude/skills/repack-mac/SKILL.md` |
| **Gemini CLI / Antigravity** | `npx skills add` or `cp` | `~/.gemini/config/skills/repack-mac/SKILL.md` |
| **Codex / Cursor / Zed / Amp** | `npx skills add` or `cp` | `~/.agents/skills/repack-mac/SKILL.md` |

---

## `WINEDLLOVERRIDES` Lifecycle Matrix

Every Wine call in `repack-mac` uses a strict, mutually exclusive override string for its phase:

| Phase | `WINEDLLOVERRIDES` | `WINEDEBUG` | Purpose |
| :--- | :--- | :--- | :--- |
| **1. Prefix Init (`wineboot --init`)** | `mscoree,mshtml=;winemenubuilder.exe=d` | `-all` | Skips Mono/Gecko prompts & desktop shortcut creation |
| **2. Repack Unpack (`setup.exe`)** | `winecoreaudio.drv=;dsound=;mmdevapi=;winemenubuilder.exe=d` | `fixme-all,err+all` | Prevents 32-bit `BASS.dll` VA crash & captures errors; keeps `winebrowser.exe` alive |
| **3. Gameplay / `reg` / `wineserver -w`** | `winemenubuilder.exe=d` | `-all` | Full game audio + D3DMetal enabled; shortcut builder disabled |

---

## How It Works

```text
1. Bootstrap          -> Check arm64 + Rosetta 2, de-quarantine & ad-hoc sign GPTK 3.0-3, init _mac/prefix (win10 + s:/g: drives)
2. Silent Unpack      -> Inspect setup.exe [Components], neuter WineBrowser -> /usr/bin/true, patch live is-*.tmp/CLS.ini, kill QuickSFV.exe
3. 6-Point Verify     -> Exit code 0 + Inno success marker + clean log + .exe check + size >= .bin + native Python MD5 check
4. Native .app Wrap   -> Bundle wine64/preloader/wineserver + share/wine/ in Contents/, launch via universal Cocoa posix_spawn host
5. macOS Integration  -> LSApplicationCategoryType = public.app-category.games (DH1001), lsregister -f, verify via screentimediagnose
```

### Self-Contained Portable Layout
Everything stays inside the release folder and `/Applications/<Game>.app`—no global `~/.wine` pollution:

```text
<ReleaseFolder>/
├── _mac/
│   ├── prefix/          # Isolated WINEPREFIX
│   ├── runtime/gptk/    # Gcenx Game Porting Toolkit.app
│   └── logs/            # inno-*.log & wine-*.log
├── Game/<Game>/         # Unpacked game files (verified via _Redist/*.md5)
└── Play <Game>.command  # Portable terminal launcher
```

---

## Caveats & Limitations

- **Apple Silicon only**: Requires `arm64` + Rosetta 2 + macOS 13+ (D3DMetal).
- **No kernel anti-cheat**: Games requiring Windows kernel-mode anti-cheat drivers (e.g., EAC/Vanguard kernel modules) will not run under Wine.
- **Component flags vary per repack**: Always inspect `setup.exe` `[Components]` before passing `/COMPONENTS=...` (e.g., `/COMPONENTS=text` works for Boltgun, other repacks may name their base component differently).

---

## License

[MIT](./LICENSE) — built by [le-dawg](https://github.com/le-dawg).
