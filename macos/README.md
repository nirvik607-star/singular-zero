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


## Native AX reader and guidance

Run `python3 -B -m macos.observe` for the fabricated fixture. With owner consent,
`python3 -B -m macos.observe --pid PID` reads that app only and prints counts.
Dylan's native AX parser now feeds the shared v2 scene and prompt compiler.
The legacy decision exercise lives in evaluation/mac_decisions.py. Only the
shared executor can consume a live plan. The agent-desktop mock adapter uses
a different data format from the actual CLI. Mac input remains disabled.


Read [the engine decision](../evaluation/candidates.md) before importing a full upstream. The goal is a complete native copilot on each platform.

## Read-only scene adapter in this branch

`macos/FixtureApp.swift` is the disposable AppKit fixture: invented text, two
`Open` buttons in separate panes, one secure `Passcode` field, an unknown box,
a hidden `Archive` button, a disabled `Save` button, a movable window and a
floating transient notice panel (`--overlay`). `macos/AXScene.swift` reads it
through Accessibility only, never sets an attribute or performs an action.
`--pid` and `--app-name` are explicit live options; missing permission is
reported as `not-authorized`, never prompted. Values of secure fields are not
read. Native element references stay in the raw snapshot; coordinates are
screen points with the display's scale, pixel size and index recorded.

`macos/scenes.py` also keeps read-only display roles (`image`,
`statictext`, `scrollarea`, `table`, `outline`, `list`) so real apps with sparse
controls still produce labeled, pointable evidence for teaching. Those roles
can be `point` targets but are never `activate` targets; unlabeled generic
containers such as `AXGroup` stay out of the target table. Text runs and images
may take their label from their non-secure value; a value equal to the label is
not duplicated.

The shared half lives in `macos/scenes.py`. It numbers roles and labels,
keeps duplicate labels as separate targets, filters hidden, unknown, window
chrome and covered controls, and hashes the whole scene, including display
and focus. `decide_and_act` reads the scene before and after the model call.
If the binding changed, it re-reads and asks again (default once) or returns
`stale`; `act` is never called with an old binding. `tests/test_scenes.py`
covers a change during decode, rejection without re-read, continuous change,
focus and display changes, overlay authority and secure-value exclusion.

`macos/changes.py` adds `compare_scenes`, a read-only summary of what a
fresh scene shows changed: added, removed, moved (screen-point delta),
enabled/secure/non-secure value state, focus, display, app, table sequence and
truncation. Duplicate labels are paired one-to-one by nearest centre; an old
answer is never treated as evidence that an effect happened. It reports
`value changed` without echoing the value and never sees secure values.
`tests/test_changes.py` covers window movement, one duplicate moving, overlay
transition, enabled/value/focus/display changes and secure-value exclusion.

The fixture also accepts `--notice-after N`, which reveals the same overlay
after N seconds so a live trial can read a before scene and an after scene
from one process. The read-only trial below shows the change and refuses a
proposal bound to the old scene; no click or type was sent.

`macos/guidance.py` computes read-only teaching geometry for one enabled,
non-secure target: a three-point expanded outline clamped to the display, the
target anchor in screen points, and a short single-line bubble placed above,
below, right or left when it fits inside an eight-point margin (otherwise
clamped inside). It never draws or injects input; secure targets and disabled
targets produce no hint. `tests/test_guidance.py` covers placement around all
edges, large targets, clipping, JSON output and secret/disabled exclusion.
From a live read-only fixture snapshot, `Open` at `(149,724,98,34)` points
gave outline `(146,721,104,40)`, anchor `(198,741)` and an above bubble
`(132,680,132,36)` inside `1728x1117` screen points.

`macos/GuidancePreview.swift` is the optional click-through preview: it reads
one guidance JSON file, draws the outline, anchor and short bubble on a
borderless transparent floating window for `--seconds N`, ignores mouse events,
never activates or steals focus and exits. Usage is
`GuidancePreview --file guidance.json --seconds 2`. It typechecks/compiles and
ran for two seconds against live fixture guidance with exit 0. A shell
`screencapture` attempt could not create an image from the display, so the
rendered pixels were not independently inspected; only geometry and process
run were verified. No click, type, send or delete is performed.

Offline checks (no keys or permissions):

```sh
python3 -B -m unittest discover -s tests
swift macos/Observe.swift --fixture | python3 -B -m evaluation.check_inventory --fixture
swift macos/AXScene.swift --fixture | python3 -B -m macos.scenes
```

Owner-run read-only fixture check (the fixture prints no data; all text is
invented). It needs existing Accessibility permission for the shell/tool that
runs `zero-axscene`; no prompt is shown.

```sh
swiftc -O macos/FixtureApp.swift -o /tmp/zero-fixture
swiftc -O macos/AXScene.swift -o /tmp/zero-axscene
/tmp/zero-fixture --seconds 12 &
/tmp/zero-axscene --pid $! | python3 -B -m macos.scenes
```

Observed on this Mac with Python 3.11.5, Swift 6.4.2 and macOS 26.0: the
baseline fixture produced `Open`, `Open`, disabled `Save`, secure `Passcode`
(no value), `Search invented notes` and non-actionable static text; `--overlay`
produced only the notice window, caption, `Dismiss` and window entries, so
controls behind it had no target ids. With `--notice-after 1 --seconds 6`,
readings at 0.4 s and 2.2 s reported `changed: added=4 removed=7 moved=0
state=0 focus`: notice window/caption/`Dismiss`/panel title were added, the
main controls and labels were removed, focus changed, no secret appeared, and
a proposal bound to the before scene was refused. Read-only Finder sampling
returned 1 window with 39 normalized entries (1 window, 1 scroll area, 37
labeled images) where the older control-only roles had returned only the
window entry.

Read-only latency, five fresh adapter processes per row on the same machine
(no input; nearest-rank p95 equals the max for five samples):

| Read | p50 | p95 (max) | Elements | Failures |
|---|---:|---:|---:|---:|
| Disposable fixture, kept open | 68.6 ms | 102.8 ms | 8 each | 0/5 |
| Adapter `--fixture` only (startup + JSON, no AX) | 8.7 ms | 11.6 ms | 6 each | 0/5 |
| Finder | 100.1 ms | 108.1 ms | 39 each | 0/5 |

These are cold-process command times, not steady-state inside a persistent
observer; subtracting startup is only a rough estimate (about 60 ms fixture,
91 ms Finder). The Windows UI Automation counterpart is still open.
