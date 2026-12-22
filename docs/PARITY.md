# What counts as a replacement

## Phase one · Experience first

Use the [Skydive launch announcement](https://openai.com/index/meet-skydive/) and [Skydive product guide](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows) plus a dated, side-by-side observation of the current product on each OS. Record OS, product build, permissions, model, hardware and task conditions. Update the comparison when the reference changes. An item missing from the table is still in scope if it is part of the reference experience. Reproduce look, placement, interaction timing and motion with original assets and code.

> **Architecture note (2026-12-22):** Parity (`G6`) remains Milestone 1 ([ADR-000](adr/ADR-000.md)). Introducing a client-side `SpendLedger`, local idle gating (`$0.00/hr` idle `[PROJECTION]`), and non-wasteful cascade routing from Day 1 ([ADR-002](adr/ADR-002.md)) eliminates dead spend without restricting frontier model quality when a task needs it.

| Dimension | Required evidence for both platforms |
| --- | --- |
| Understand | Natural spoken and typed goals, follow-ups, corrections, interruptions, partial ambiguity and novel combinations in unseen apps. No required wake phrase. Suppress ambient speech and echo. Only final user instructions authorize effects. |
| See | Observe native windows, browser structure, menus and app interfaces. Use authorized source or developer interfaces where useful. Handle custom visuals when accessibility is sparse. Test mixed scaling, occlusion, scrolling, display changes and repeated labels. |
| Operate | Launch, switch, navigate, select, click, drag, scroll, adjust sliders, edit and recover across apps. Include a previously unseen custom canvas. Respect keyboard, pointer and focus takeover even mid-gesture. |
| Write | Literal dictation preserves words exactly once in the intended field. Authored writing gathers relevant permitted context, distinguishes sources and creates an unsent draft. Independently verify caret, surrounding text and content. Preserve clipboard and existing work. |
| Investigate | Research current public information, open and compare sources, navigate sites and test software. Let the person handle authentication, credentials, approvals and irreversible decisions. Resume from new evidence. |
| Teach | Point, outline, draw lines, show short bubbles at real controls, explain, let the user do the step and reobserve. Withdraw stale guidance. Show genuine intermediate findings during inference. |
| Collaborate | Wake-free conversation, silent visual mode and optional full-duplex voice. Speak and listen concurrently, reject echo, accept interruption. One compact borderless surface, no rectangular backdrop, no stolen focus. Match shortcuts, preferences, usage feedback and responsiveness. |
| Develop | Coordinate three coding assistants across displays. Distinguish real questions, blocked work and completed runs. Surface the highest-priority decision without taking over input. Support prompt writing, implementation and testing workflows. Never approve for the user. |

**Measurement.** Build a reference matrix before declaring parity. Use the same machine, fresh equivalent task states, cold and warm runs, randomized order and multiple people. Record end of speech to first meaningful feedback, first visible correct effect and verified goal separately. Report p50, p95, sample count, timeouts, cancellations, errors and unresolved trials for each interval. Pair timing with task success, interruption response, number of corrections, visual side-by-side ratings and willingness to use Zero instead. Do not discard slow failures or count an acknowledgment as a result. Require matching or better task outcomes and timing across every category, reviewed visual and interaction fidelity, and zero uncontrolled actions. A missing reference measurement stays open.

## Checkpoints

1. **G0 · Baseline.** Reproduce the installed behavior and evidence limitations. Keep a runnable preview and record source provenance. [Initial evidence](../evaluation/baseline.md).
2. **G1 · Select the engine.** Compare existing full decision loops on identical changing observations with all tools replaced by recorders. Include the strongest authorized AI available. Measure failure modes and integration burden. Current extracts only test the interface.
3. **G2 · Transfer.** Blind test new applications, paraphrases, remapped controls, negative requests and interruption. Disable the planner and verify no actions. A new phrase or app-specific recipe invalidates that result.
4. **G3 · Native effect.** One executor per device. Use isolated owner-run trials with independent checks for navigation, gestures and editing. Stop on uncertainty or drift. Keep platform-specific safety implementations.
5. **G4 · Visual and conversational continuity.** Complete real tasks with changing screens, visual fallback, teaching, background reasoning, live correction, echo rejection and local interruption. Prove a custom app and an unfamiliar web task.
6. **G5 · Daily development.** Run paired development sessions across monitors, including three assistants, task switching, prompt authoring, debugging, tests and decision prioritization. Measure completed work and interruptions.
7. **G6 · Replacement.** Close every matrix gap against the then-current product on each OS. Require repeated independent use and the owner's sign-off. No intermediate speed multiplier, claim of local operation or demo substitutes for this gate.

## Phase two · Preserve the result while cutting cost

Freeze the accepted reference behavior and compare each cheaper implementation against it. Measure total work, token use, latency, accuracy, memory, energy and extra charges on the same coding workload. Target at least 80% and preferably 90% or more of direct coding throughput on an approximately $20 plan, with negligible additional spend. This is a work target, not a promise that any subscription grants API access.

Work down from the expensive reference. Cache unchanged observations, extract compact native structure first, send only needed context, reuse verified state, batch predictable proposals and revalidate before each effect. Move stable mechanical tasks into tested code. Route uncertain decisions to capable models. Evaluate smaller specialized models for speech, grounding, context selection, tool choice and verification. Train only with licensed, consented or synthetic data. Keep a held-out transfer set and roll back regressions. Long-term stretch target is equivalent offline use within 12 GB concurrent GPU memory, including desktop and duplex audio.

Consent, local interruption, credential protection and authorization remain required in both phases. The first phase has no fixed model-size or inference-efficiency constraint.
