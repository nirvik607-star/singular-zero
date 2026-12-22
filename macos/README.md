# Mac development entry point

Use a Mac with Python 3.12, Swift and AppKit (Xcode command line tools). From the repository root, run this check first. It builds the Swift observer against a fabricated inventory. The fixture path requires no desktop permissions, network or key.

```sh
set -o pipefail
python3 -B -m unittest discover -s tests
swift macos/Observe.swift --fixture | python3 -B -m evaluation.check_inventory --fixture
```

Expected summary is `applications=3 foreground=1`. The Swift program has not been compiled on a Mac by the original Windows author. Record the macOS, Swift and Python versions in the first PR.

For a separate owner-run, read-only check, explicitly select the native inventory. It counts regular running applications up to 150 and marks which is frontmost. It uses schematic rows with all targets disabled. It emits no names, app IDs, process IDs or real locations. This is not a window list or an input driver.

```sh
swift macos/Observe.swift --running-apps | python3 -B -m evaluation.check_inventory
```

## First Mac PR

1. Use [the fork instructions](../CONTRIBUTING.md). Keep existing Windows work runnable.
2. Build a disposable AppKit fixture with duplicate controls, one secure text field, an overlay and a movable window. Start with invented data. Test that unknown or sensitive fields are excluded and hidden controls lose authority.
3. Add a read-only Accessibility adapter for that fixture, behind an explicit local option. Report missing authorization without triggering consent dialogs. Keep native references local. Distinguish screen points from pixels and record display and focus changes. Never use the inventory's virtual positions for input.
4. Share a normalized scene with the Windows developer. Provide the before and after observations and expected refusal when a stale answer arrives. Port the same regression to UI Automation before adding gestures.
5. Reuse the shared model comparison. Keep private app data out of it. No additional planner, credential flow, global shortcut or desktop executor.

Read [the engine decision](../evaluation/candidates.md) before importing a full upstream. The goal is a complete native copilot on each platform.

## Stage 0 Python adapter (`macos/adapter/`)

[`macos/adapter/agent_desktop_adapter.py`](adapter/agent_desktop_adapter.py) implements the shared `zero_core.platform_adapter.PlatformAdapter` contract around pinned [`vercel-labs/agent-desktop`](https://github.com/vercel-labs/agent-desktop) commit `821a25e67d49bfb8824e643903a27dde4c418dae` (Apache-2.0) and its echo-paced typing readback contract (`76cee7d`). It leaves `macos/Observe.swift` unchanged and keeps all native refs local.

- **Injectable offline transport**: defaults to fail-closed so unit tests run identically on Linux, macOS, and Windows with no desktop permissions or network.
- **Observation translation**: emits `zero.ad.raw.v1` (`screen_points`, `display`, `focus`, `window_id`, `inventory_complete`) for `zero_core.scenes.normalize_scene`, stripping secure text field values.
- **Safety boundaries**: enforces `is_interrupted()` (`Esc×2` within 1.0 s + stop/takeover, 0 cloud calls), fail-closed `is_sensitive_window()` (Private Browsing, Incognito, Keychain Access, 1Password, Bitwarden, System Settings password sheets), `zero_core.provdom.evaluate_action(...)`, and `details.typing` readback verification (`expected_text == readback_text`, `sent_count == 0`).
- **Local undo**: `restore_undo()` restores `draft_text`, `window_geometry`, and `tab_focus` locally.

Run the shared core entry point and offline macOS adapter tests from the repository root:

```sh
python3 -B -m unittest -v tests/test_mac_adapter.py
python3 -B -m zero_core.app --dry-run
python3 -B -m zero_core.app --replay
```

