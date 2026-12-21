# Continue development here

Read [the release target](docs/PARITY.md) before changing code. The core question is whether an AI can select the right desktop operation from current evidence across unfamiliar contexts. Early work optimized the interpreter of particular commands. That produced good parser scores even when people saw the wrong outcome. Keep the Windows bar available as a reference while comparing existing agents.

## Where we stopped

- The Windows path is `Zero.cmd → main.py --bar → Bar(Studio) → voice.py → finish_phrase → local routing → target.py`. Read [the evidence map](evaluation/baseline.md). The known successful foreground and dictation trials belong to earlier private builds. Fresh installs have not been verified with live speech.
- A request to see the desktop's open windows produced a numbered list. The person wanted the system's native overview. Treat this as a semantic and visual outcome test. Do not add a phrase-to-shortcut mapping. Require the planner to choose a native operation given the OS and current capabilities. Inspect the resulting state independently.
- Offscreen tests cover the current preview. Two open requirements from earlier design tests remain red conceptually. The live bar must reach a real planner without falling through to its legacy parser, and a pending plan must lose authority on correction, takeover or a changed target. Only the isolated comparison currently checks proposal binding.
- The comparison adapts context and parsing components. It has never run either complete upstream controller. Both local runs missed five of seven cases. No clear winner. The shared model has no permission to act on a computer.

## Current plan (Mac loop, 2026-12-21)

Completed on `codex/mac-observation` (pushed to fork, draft PR #1):
read-only scene diff, delayed-overlay fixture check, display-role coverage,
and shared spoken-goal fixtures with a lexical floor. Latest evidence:
25 scene tests plus 3 speech tests (28 offline total); live before/after
added=4 removed=7 focus changed, stale old binding refused, no secret
leaked; Finder read-only returned 39 normalized entries. Spoken-goal
baseline scored 10/14 (71.4%): clear 3/3, correction 1/2, held-out 1/4;
misses asked rather than acting wrong. See `evaluation/speech.md`.

Next smallest parity piece:
1. Add read-only pointing/teaching hints on Mac: from a normalized Scene
   target, compute a screen-point outline and short bubble placement that
   stays inside the display, without drawing or input yet. Shared geometry
   tests first; then a disposable read-only overlay preview behind an
   explicit option if a window is needed.
2. Keep clicks/types/sends/deletes limited to the disposable fixture unless
   owner approves; record latency for real AX reads.

## Mac observation update (local branch `codex/mac-observation`)

- Added `zero_core/scenes.py` and `tests/test_scenes.py`: normalized read-only scene with screen-point coordinates, display scale/pixels, focus and content binding. Hidden, unknown, chrome and covered controls get no target ids; secure values are excluded. `decide_and_act` re-reads and asks again or returns `stale` when the binding changes during the model call; it never acts on the old binding.
- Added `macos/FixtureApp.swift` (disposable AppKit fixture) and `macos/AXScene.swift` (read-only Accessibility adapter; explicit `--pid`/`--app-name`, reports `not-authorized` without prompting, records display and focus, never uses inventory positions for input).
- Offline suite and both Swift fixtures passed on this Mac (Python 3.11.5, Swift 6.4.2). Owner-run baseline and `--overlay` reads produced the expected normalized scenes. No Windows UIA port yet; nothing pushed.

## Next three pull requests

1. **Shared inference**. Review [candidate boundaries](evaluation/candidates.md). Run the same two contexts on one authorized capable model, record exact model ID, configuration, time, token counts, failures and cost. Try the upstream decision loops with a recorder substituted for every tool. With the planner disabled, verify zero proposals. Keep the same safety and scoring rules. A specific site or app must never be an action name.
2. **Mac and Windows observation**, in parallel. Start with a disposable view containing two panes with repeated labels, a secure field, a transient overlay and a layout change. Add fixture builders on both platforms and compare their normalized outputs. Keep the OS reference locally. Redact before serialization. Add a target revision that changes on cover, reveal and focus changes even when geometry returns to its previous value.
3. **Closed-loop simulation**. Run a full candidate against a changing fake desktop. Separate actions from independent observations. Model a no-op, successful change, unexpected dialog, stale control and interrupted write. Stop on an uncertain effect. Use the results to choose a core and document rejected alternatives. Only then wire the winner behind a reversible preview option and run user-led isolated trials.

Record new findings here and keep owner-only measurements private. Do not bring private project history, provider balances, live transcripts or binaries into the repository.
