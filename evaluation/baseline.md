# G0 evidence and first G1 comparison

## Windows lineage

The private Windows pilot showed that a narrow interpreter can score well in replay and still fail on a real microphone. Earlier user trials confirmed that a blank Comet window eventually reached the foreground and that a short literal insertion appeared in a focused empty Codex editor. Neither result demonstrates general navigation. A follow-up site request failed, an earlier write was held, and an overview request produced an internal list instead of the intended native interface. No current claim of automatic recovery, cross-app reliability or complete visual parity.

The public copy retains the 1221.6 preview APIs, changes installation paths, removes private source dependencies and starts muted. It uses optional wake detection, local parser and guarded worker. The advisory classifier and control selector do not plan arbitrary tasks. OpenDive helpers handle text and placement. The general planner is disconnected. Offscreen Windows tests passed using an existing environment. A clean install and live public-build trial remain open.

## Comparison on invented observations

One Windows CPU session, Gemma 3 4B IT Q4_K_M, llama-completion, four threads, GPU off, temperature zero, 1536 context, 64 generated token limit. Same JSON grammar, action vocabulary and scenes. Cold process per task. Local inference only. Measured from invocation through process exit and proposal check, including failures. Median p50 and nearest-rank p95, seven observations per adapter. Local API cost $0. This is too small to rank the agents.

| Adapted context | Matches | Wrong | Invalid | Failures | p50 | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Jump Master | 2 | 2 | 3 | 5/7 | 8,945 ms | 9,219 ms |
| LocalDive | 2 | 3 | 2 | 5/7 | 9,361 ms | 9,458 ms |

| Synthetic case | Jump Master ms | LocalDive ms |
| --- | --- | --- |
| workspace | match 9106 | match 9219 |
| browser | invalid 8998 | invalid 9373 |
| studio | invalid 8862 | invalid 9458 |
| ambiguous | wrong 8920 | wrong 9283 |
| correction | wrong 9219 | wrong 9361 |
| cancel | match 8503 | match 8815 |
| reordered | invalid 8945 | wrong 9403 |

An initial unconstrained Jump workspace probe produced invalid output (one failure in one attempt, 10,961 ms). The format constraint improved that case. A separate diagnostic browser run produced a point at target zero. The validator discarded it. There was no mouse, microphone, image, live app, network call or state change in these model comparisons.

**Decision.** Reject this cold configuration as a live controller. Neither adapter has earned selection. Keep the table and strict rejection behavior, compare a stronger model with identical inputs, then evaluate the upstream loops intact with all actuators replaced. Test model quality separately from startup, steady-state latency, perception and full task completion. These seven public fixtures are development cases. They cannot serve as blind acceptance evidence.
