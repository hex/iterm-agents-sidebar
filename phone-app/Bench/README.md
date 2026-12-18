# Terminal engine bench

The bench compares the two terminal engines that spec §6 names for the phone app
(`docs/superpowers/specs/2026-11-05-phone-access-design.md`). Both run in one iOS app behind a switch:

- **SwiftTerm**: the iOS `TerminalView` from SwiftTerm 1.99.5, drawn with Core Graphics, or with Metal
  (`swiftterm-metal`).
- **Ghostty**: libghostty-vt from Ghostty's `vt-1.0.2` tag. The bench feeds it bytes, takes its replies
  from the write callback, encodes keys with its key encoder, and draws its render state with a small
  Core Graphics renderer of its own (`App/GhosttyEngine.swift`).

The results and the recommendation are in [RESULTS.md](RESULTS.md).

## Layout

| Path | Contents |
|---|---|
| `Recordings/` | What a phone's tmux client receives from Claude Code, Codex and `seq 1 200000`, with tmux's own screen at each mark |
| `Tools/record.py` | The recorder that made them |
| `Tools/summarize.py` | Prints the tables in `RESULTS.md` from the reports |
| `Results/` | The reports, logs and screenshots `RESULTS.md` cites, and `screen-check-mutants.swift`, which prints how sensitive the screen check is |
| `Sources/TermBenchKit/` | Recording loader, both engines headless, screen comparison, key bytes, the `/term/<id>/ws` client |
| `Tests/TermBenchKitTests/` | `swift test` for the kit |
| `App/` | The bench app: engines on screen, the key bar, the automatic suite |
| `UITests/` | Hardware-keyboard key bytes from each engine |
| `build-ghostty.sh` | Builds `Vendor/ghostty-vt.xcframework` (not in git) |
| `run-bench.sh` | Builds the app in Release, runs the suite or the memory runs on a Simulator or an iPhone, and collects the reports |

## Build

You need Xcode 27.2, an iOS 27 Simulator runtime, and Zig 0.17.x (`zig version`).

1. Build libghostty-vt. The script clones Ghostty's `vt-1.0.2` tag into the folder you name, checks its
   commit, and builds the XCFramework for macOS, iOS and the iOS Simulator (arm64 only):

   ```sh
   TERM_BENCH_WORK=/path/to/scratch ./build-ghostty.sh
   ```

2. Run the kit's tests:

   ```sh
   swift test
   ```

3. Build the app. A command-line build needs `-skipPackagePluginValidation`, because SwiftTerm runs a
   build-tool plugin (`SwiftTermBuildInfoPlugin`) that Xcode otherwise asks you to trust in its UI.
   The Simulator build must be arm64 only, because the XCFramework's Simulator slice is.
   `ENABLE_CODE_COVERAGE=NO` keeps coverage counters out of SwiftTerm and the app, which a plain
   `xcodebuild build` of this project put there. `CLANG_COVERAGE_MAPPING=NO` keeps the coverage
   linker arguments out:

   ```sh
   xcodebuild -project TermBench.xcodeproj -scheme TermBench -configuration Release \
       -destination 'platform=iOS Simulator,name=iPhone 18 Pro' -skipPackagePluginValidation \
       ONLY_ACTIVE_ARCH=YES ENABLE_CODE_COVERAGE=NO CLANG_COVERAGE_MAPPING=NO build
   ```

A device build signs with the team in `phone-app/Local.xcconfig` (see
[Phone builds](../../docs/development.md#phone-builds)) and the
bundle id `com.hexul.agents-sidebar.termbench` from `Bench.xcconfig`.

## Run

One command builds the Release app, installs it, runs it, and copies its reports, consoles and
screenshots to the output folder:

```sh
./run-bench.sh [--clean] sim <simulator-udid> <out-dir> [suite|memory]
./run-bench.sh [--clean] device <device-id-or-name> <out-dir> [suite|memory]
```

- `suite` (the default) runs every workload for every engine in one launch. Its report is
  `<out-dir>/termbench-results.json`, its console `console-suite.log`, and its screenshots
  `<out-dir>/screens/` from a Simulator or `<out-dir>/Documents/screens/` from an iPhone.
- `memory` launches the app once per engine. Each launch mounts one view, streams Claude Code into it for
  60 s and samples the footprint every second. The reports are `termbench-memory-<engine>.json` and
  the consoles `console-memory-<engine>.log`.
- `--clean` uninstalls the app from the Simulator or the iPhone and deletes the build's DerivedData when
  the script ends, whether it succeeded or not.

The script exits 0 only when every launch printed `TERMBENCH-DONE`. DerivedData goes to
`$TERMBENCH_DERIVED_DATA`, or `$TMPDIR/termbench-derived-data` when that is unset.

`xcrun devicectl list devices` lists device ids. The device run needs the iPhone unlocked, with
Developer Mode on. On an iPhone, the decision's run is:

```sh
./run-bench.sh device <device-id> out/iphone-memory memory
./run-bench.sh --clean device <device-id> out/iphone suite
python3 -I Tools/summarize.py out/iphone/termbench-results.json out/iphone-memory/termbench-memory-*.json
```

`Tools/summarize.py` prints the Markdown tables `RESULTS.md` shows. It needs Python 3.12 or later and
reads the stream sizes from `Recordings/`.

The hardware-keyboard test runs on a Simulator:

```sh
xcodebuild -project TermBench.xcodeproj -scheme TermBench -destination 'platform=iOS Simulator,name=iPhone 18 Pro' \
    -skipPackagePluginValidation ONLY_ACTIVE_ARCH=YES test
```

It has not finished a run yet: `RESULTS.md`, "Keys from a hardware keyboard", says where it stalls.

The screen check's sensitivity runs on a Mac. Copy `Results/screen-check-mutants.swift` into
`Tests/TermBenchKitTests/`, run it, then delete the copy:

```sh
mkdir -p out
cp Results/screen-check-mutants.swift Tests/TermBenchKitTests/ScreenCheckMutants.swift
MUTANT_OUT="$PWD/out/screen-check-mutants.txt" swift test --filter screenCheckMutants
rm Tests/TermBenchKitTests/ScreenCheckMutants.swift
```

The app takes these launch arguments:

| Arguments | What the app does |
|---|---|
| `-suite` | Runs every workload, writes `Documents/termbench-results.json` and `Documents/screens/`, and exits |
| `-memory <engine>` | Mounts one engine, streams Claude Code into it for 60 s, samples the footprint every second, writes `Documents/termbench-memory-<engine>.json`, and exits |
| `-keys <engine> [-preamble]` | Shows the engine with the keyboard focused, and shows the bytes each key sends. `-preamble` first feeds the stream up to Claude Code's prompt, which turns on application cursor keys |
| `-show <engine> <recording> <mark>` | Replays a recording up to a mark and compares the screen with tmux's |

`<engine>` is `swiftterm`, `swiftterm-metal` or `ghostty`.

## Recording again

`Tools/record.py` starts its own tmux server (socket `termbench-rec`) and drives Claude Code, Codex or
`/bin/sh` in it. Run it with Python 3.12 or later, from outside tmux:

```sh
env -u TMUX -u TMUX_PANE python3 -I Tools/record.py claude --out Recordings --cwd <trusted folder>
```

The scenarios are `claude`, `codex` and `shell`. Claude Code and Codex start in `--cwd`, which they
must already trust. The recorder replaces the user name, home folder name and host name with
placeholders of the same length. It refuses to write a recording that still contains one of them or an
e-mail address.
