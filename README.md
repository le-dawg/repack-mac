<div align="center">

# repack-mac

**Apple Silicon macOS compatibility-layer operations for Windows repacks — deterministic Python CLI verification, zero Wine-Staging crashes, native `.app` packaging, and optional `--enable-screentime` enforcement.**

[![CI](https://github.com/le-dawg/repack-mac/actions/workflows/ci.yml/badge.svg)](https://github.com/le-dawg/repack-mac/actions/workflows/ci.yml)
[![skills.sh](https://img.shields.io/badge/skills.sh-le--dawg%2Frepack--mac-111111?style=for-the-badge)](https://skills.sh)
[![Platform](https://img.shields.io/badge/macOS-Apple%20Silicon%20%2B%20Rosetta%202-000000?style=for-the-badge&logo=apple)](https://github.com/le-dawg/repack-mac)
[![Engine](https://img.shields.io/badge/Engine-GPTK%203.0--3%20%2B%20D3DMetal-0A7ACA?style=for-the-badge)](https://github.com/Gcenx/game-porting-toolkit)
[![License: MIT](https://img.shields.io/badge/License-MIT-2ea44f?style=for-the-badge)](./LICENSE)

[CLI Tooling](#deterministic-cli-tooling) • [Quick Install](#quick-install) • [Why Repacks Break](#why-repacks-break-on-apple-silicon) • [How It Works](#how-it-works) • [Compatibility Corpus](#compatibility-corpus) • [Security](./SECURITY.md)

</div>

---

Running FitGirl, DODI, and Inno Setup Windows repacks on Apple Silicon normally turns into a graveyard of 10-millisecond crashes, stuck `QuickSFV.exe` windows, UTF-16 Inno log false positives, symlink-escape hazards, and unattributed `wine64-preloader` processes.

`repack-mac` pairs a three-stage [Agent Skill](./skills/repack-mac/SKILL.md) with tested, zero-dependency Python CLI utilities (`tools/repack_mac/cli.py` and `skills/repack-mac/scripts/repack_mac/cli.py`) emitting versioned JSON contracts (`schema_version: "1.0"`) and an explicit `0 / 2–7` exit-code ladder.

> **Clean-room tooling only:** Zero copyrighted game files, binaries, or warez links are included. See [SECURITY.md](./SECURITY.md) for the untrusted-installer threat model.

---

## Deterministic CLI Tooling

Every subcommand runs offline with Python 3.10+ (stdlib only) and supports `--json`:

```bash
# From repo root (or invoke skills/repack-mac/scripts/repack_mac/cli.py directly)
python3 -m tools.repack_mac.cli doctor --min-free-gib 16 --json
python3 -m tools.repack_mac.cli inspect-inno _mac/logs/inno-gptk.log --json
python3 -m tools.repack_mac.cli patch-cls _mac/prefix/drive_c/users/crossover/Temp/is-123.tmp/CLS.ini --json
python3 -m tools.repack_mac.cli verify-md5 Game/_Redist/fitgirl.md5 Game --json
python3 -m tools.repack_mac.cli patch-wine-plist "/Applications/<Game>.app/Contents/MacOS/wine64" --bundle-id com.example.game --json
python3 -m tools.repack_mac.cli threat-check "<repack_root>" --json
python3 -m tools.repack_mac.cli redact-log _mac/logs/inno-gptk.log --out /tmp/redacted.log --json
python3 -m tools.repack_mac.cli uninstall-plan "<repack_root>" --app-bundle "/Applications/<Game>.app" --bundle-id com.example.game --json
```

Run the automated fixture suite locally:

```bash
python3 -m unittest discover -s tests -v
```

---

## Why Repacks Break on Apple Silicon

| Failure Mode | Root Cause | How `repack-mac` Solves It |
| :--- | :--- | :--- |
| **32-bit Installer Chiptune Crash** | `setup.exe` aborts ~10 ms after start (`ntdll.so` `virtual.c:1032 alloc_pages_vprot` 8 TiB VA ceiling from 32-bit `BASS.dll`) | Scopes `winecoreaudio.drv=;dsound=;mmdevapi=` **only** to `setup.exe`, preserving full audio for 64-bit play |
| **Wine-Staging 11.x WoW64 Crash** | `wine-staging-11.x` PE-WoW64 hits `virtual_setup_exception` (`c00000fd` stack overflow) | Pins **Gcenx GPTK 3.0-3** (`wine64` 7.7 + D3DMetal) as primary engine |
| **`winebrowser.exe=d` & UTF-16 Logs** | Disabling `winebrowser.exe` breaks `[Run]` URLs (`code 126`); UTF-16LE Inno logs confuse naive UTF-8 scanners | Points `HKCU\Software\Wine\WineBrowser\Browsers` to `/usr/bin/true`; `inspect-inno` decodes UTF-16 & filters URL/`host.cmd` noise |
| **`QuickSFV.exe` Silent Hang** | Inno `[Run]` launches QuickSFV GUI even under `/VERYSILENT` | Kills only `QuickSFV.exe` matching `fitgirl.md5`, then runs `verify-md5` (with traversal & symlink guards) |
| **FreeArc OOM During Unpack** | `srep`, `lollypop2`, or `magic` exceeds Rosetta/Wine memory limits | Live-patches `CLS.ini` via `patch-cls` and escalates `(base -> ram2g -> AVX+ram2g)` |
| **Broken `.app` & `wineserver` `0.12s` Abort** | Missing `l_intl.nls` aborts `wineserver`; GPTK `wine64` & `preloader` embed `com.codeweavers.CrossOver.wineloader` + `LSUIElement=1` | Copies `share/wine/`, bans symlinks in `Contents/MacOS/`, patches 1,071-byte `__TEXT,__info_plist` via `patch-wine-plist`, signs inside-out |
| **Unsafe Teardown & Prefix Symlinks** | `dosdevices/z: -> /` & `users/crossover/* -> ~/...` risk accidental traversal; `tccutil` after `lsregister -u` fails (`-10814`) | `uninstall-plan` enforces `tccutil` -> `lsregister -u` -> Dock `PlistBuddy` + `cfprefsd`/`Dock` -> `find -xdev -type l -delete` -> `rm -rf` retry |

---

## Quick Install

### Option 1: Universal Agent Skills CLI (Recommended)
```bash
npx skills add le-dawg/repack-mac -g
```

### Option 2: Idempotent `rsync -a --delete` per Agent Host
```bash
# Antigravity / Gemini CLI
git clone --depth 1 https://github.com/le-dawg/repack-mac.git /tmp/repack-mac && \
  mkdir -p ~/.gemini/config/skills/repack-mac && \
  rsync -a --delete /tmp/repack-mac/skills/repack-mac/ ~/.gemini/config/skills/repack-mac/ && \
  rm -rf /tmp/repack-mac

# Claude Code
git clone --depth 1 https://github.com/le-dawg/repack-mac.git /tmp/repack-mac && \
  mkdir -p ~/.claude/skills/repack-mac && \
  rsync -a --delete /tmp/repack-mac/skills/repack-mac/ ~/.claude/skills/repack-mac/ && \
  rm -rf /tmp/repack-mac

# Universal .agents discovery (Cursor, Codex, Zed, Amp)
git clone --depth 1 https://github.com/le-dawg/repack-mac.git /tmp/repack-mac && \
  mkdir -p ~/.agents/skills/repack-mac && \
  rsync -a --delete /tmp/repack-mac/skills/repack-mac/ ~/.agents/skills/repack-mac/ && \
  rm -rf /tmp/repack-mac
```

---

## How It Works

```text
1. Doctor & Threat Check -> `repack-mac doctor --json` (hw.optional.arm64 + Rosetta 2) & `threat-check`
2. Bootstrap & Unpack    -> GPTK 3.0-3 + _mac/prefix (win10 + s:/g:), /COMPONENTS=<base>, CLS.ini + AVX retry ladder
3. Verify                -> `inspect-inno` (UTF-16 + URL/host.cmd filter) + `verify-md5` (traversal-safe)
4. Native .app Wrap      -> Standalone Mach-O copies + share/wine/ + `patch-wine-plist` (1071B) + inside-out codesign
5. Optional Screentime   -> `--enable-screentime`: Cocoa _lockoutEngaged KVO (600ms gate); Developer ID (.1.13) required on Tahoe
6. Clean Uninstall       -> `uninstall-plan`: SaveGames backup -> tccutil -> lsregister -u -> Dock PlistBuddy -> unlink symlinks -> rm -rf
```

### Deep References (Progressive Disclosure)
- [`skills/repack-mac/SKILL.md`](./skills/repack-mac/SKILL.md) — Core skill playbook
- [`skills/repack-mac/references/contracts-and-exit-codes.md`](./skills/repack-mac/references/contracts-and-exit-codes.md) — JSON envelope, exit-code ladder (`0`, `2–7`), and threat checklist
- [`skills/repack-mac/references/rca-and-wine-matrix.md`](./skills/repack-mac/references/rca-and-wine-matrix.md) — Binary RCAs, retry escalation, and clean-slate teardown
- [`skills/repack-mac/references/macos-bundle-screentime.md`](./skills/repack-mac/references/macos-bundle-screentime.md) — `.app` bundle internals & optional `--enable-screentime` module (`USUsageTrust -67050` on Tahoe)

---

## Compatibility Corpus

Structured compatibility records live in [`compat/matrix.csv`](./compat/matrix.csv). Contributions via [Compatibility Report](./.github/ISSUE_TEMPLATE/compat_report.yml) are welcome (run `repack-mac redact-log` before submitting logs).

---

## License

[MIT](./LICENSE) — built by [le-dawg](https://github.com/le-dawg).
