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
spoken-goal fixtures with lexical floor (10/14), teaching geometry, and a
click-through `macos/GuidancePreview.swift` overlay. Latest: 35 offline tests
pass; live fixture guidance target `(149,724,98,34)` gave outline
`(146,721,104,40)` and above bubble `(132,680,132,36)` in `1728x1117`.
Preview compiled and ran 2 s exit 0; screenshot from shell failed, so pixels
were not independently inspected. No clicks/types/sends/deletes.
Read-only latency (five cold processes; p95=max here): fixture p50 68.6 ms /
p95 102.8 ms, 0/5 failures, 8 elements; `--fixture` startup-only p50 8.7 ms /
p95 11.6 ms; Finder p50 100.1 ms / p95 108.1 ms, 0/5 failures, 39 elements.

Next smallest parity piece:
1. Add an optional persistent read-only observer session (explicit `--watch N`
   or similar) to measure steady-state AX latency without cold Swift startup,
   and keep a change counter. Offline fixtures first; no input.
2. Then add owner-approved read-only checks on a real app with clear buttons;
   keep clicks/types/sends/deletes limited to the disposable fixture.

## Mac observation update (local branch `codex/mac-observation`)

- Added `zero_core/scenes.py` and `tests/test_scenes.py`: normalized read-only scene with screen-point coordinates, display scale/pixels, focus and content binding. Hidden, unknown, chrome and covered controls get no target ids; secure values are excluded. `decide_and_act` re-reads and asks again or returns `stale` when the binding changes during the model call; it never acts on the old binding.
- Added `macos/FixtureApp.swift` (disposable AppKit fixture) and `macos/AXScene.swift` (read-only Accessibility adapter; explicit `--pid`/`--app-name`, reports `not-authorized` without prompting, records display and focus, never uses inventory positions for input).
- Offline suite and both Swift fixtures passed on this Mac (Python 3.11.5, Swift 6.4.2). Owner-run baseline and `--overlay` reads produced the expected normalized scenes. No Windows UIA port yet; nothing pushed.

## Next three pull requests

1. **Shared inference**. Review [candidate boundaries](evaluation/candidates.md). Run the same two contexts on one authorized capable model, record exact model ID, configuration, time, token counts, failures and cost. Try the upstream decision loops with a recorder substituted for every tool. With the planner disabled, verify zero proposals. Keep the same safety and scoring rules. A specific site or app must never be an action name.
2. **Mac and Windows observation**, in parallel. Start with a disposable view containing two panes with repeated labels, a secure field, a transient overlay and a layout change. Add fixture builders on both platforms and compare their normalized outputs. Keep the OS reference locally. Redact before serialization. Add a target revision that changes on cover, reveal and focus changes even when geometry returns to its previous value.
3. **Closed-loop simulation**. Run a full candidate against a changing fake desktop. Separate actions from independent observations. Model a no-op, successful change, unexpected dialog, stale control and interrupted write. Stop on an uncertain effect. Use the results to choose a core and document rejected alternatives. Only then wire the winner behind a reversible preview option and run user-led isolated trials.

Record new findings here and keep owner-only measurements private. Do not bring private project history, provider balances, live transcripts or binaries into the repository.
