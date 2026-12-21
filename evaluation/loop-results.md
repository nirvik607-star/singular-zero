# G1 · What happens after a model answers?

The earlier comparison tested one suggestion at a time. This experiment runs the outer stepping methods from [Jump Master](../zero_core/upstream/jump_loop.py) and [LocalDive](../zero_core/upstream/localdive_loop.py) on a synthetic desktop. Review [the trial adapters](loop_trial.py) and [the source notices](../THIRD_PARTY.md).

## Reproduce

From the repository root with Python 3.12, run the following offline checks.

```sh
python -B -m unittest discover -s tests
python -B -m evaluation.loop_trial
```

The default uses deterministic provider doubles. To run actual local inference on the two positive scenarios using an existing trusted llama.cpp installation, add these explicit paths.

```sh
python -B -m evaluation.loop_trial --exe /path/to/llama-completion --model /path/to/model.gguf
```

The command returns nonzero on an unexpected outcome. The local experiment has no hosted mode, device permissions, live data or desktop actuator. An invalid model choice is a failed task. The replay includes deliberate failures, where correct refusal is the expected result.

## What ran

- Jump Master's original outer `_run` handles turn limits, cancellation, repeat tracking and completion. A text-only turn adapter, supplied frames, a deterministic final verifier and no-input recorder replace the stock internals. Early completion is disabled.
- LocalDive's original `AgentLoop.run` handles queued actions, parsing, validation, duplicate checks, failure limits and completion. Its executor double reports whether an observation changed. Only an opaque synthetic click and a completion claim are available.
- Both use a common independent check of the final heading. The model never receives the expected answer. A positive observation ends the local model trial. One invocation picks one control. The separate queued-action replay injects two proposed steps at once.
- The model uses the same compact context adapters and constrained JSON settings as [the first comparison](baseline.md). These runs measure the combined adapters and their doubles. Neither full native application, stock model driver, visual stack nor desktop input was exercised. The verifier asymmetry means these are integration probes, not a ranking.

## Local inference on Windows

One trial per scene and context. Gemma 3 4B IT Q4_K_M, CPU four threads, temperature zero, 1536 context, 64-token output limit, cold llama-completion process per decision. Times are entire synthetic task durations including model load, rejection and verification. Median p50 and nearest-rank p95 include failures. Token counts unavailable. No provider calls or API cost.

| Adapter | History screen | Two-stage audio panel | Failures | p50 | p95 |
| --- | --- | --- | ---: | ---: | ---: |
| Jump Master | Invalid proposal, 11.771 s | Wrong first choice, 9.227 s | 2/2 | 10.499 s | 11.771 s |
| LocalDive | Invalid proposal, 9.562 s | Two recorded choices, target observed, 18.733 s | 1/2 | 14.147 s | 18.733 s |

In the second scene the same reference that opened the audio panel becomes its close button. The meter exists only in the new view. The successful run made a second model call with that view. There was no real music application or real click. With two samples the p95 is just the slower observation.

## Scripted failure probes

- A cover followed by a reveal restored identical content. Comparing snapshots alone accepted an outdated result. The owner now advances its revision on every published transition and consumes tickets once. The old response fails even when the snapshot matches again. A native observer must still reliably publish those events.
- In the wrong-page case the LocalDive executor double reported a change and the scripted planner claimed completion. The outer loop returned done. The independent check observed Downloads instead of History and marked it unverified. This demonstrates the risk of an inadequate executor signal. It does not establish a defect in the stock LocalDive executor.
- LocalDive's queued second click lost its ticket after the first effect. Reusing its ID on a new screen would be unsafe. A fresh observation alone does not authorize a queued action.
- Other cases include disabled planning, takeover, correction, a new dialog, a missing result, unknown tool, no effect and false completion. Both disabled runs made zero model proposals and recorded zero actions.
- Whole replay trial timing including fixture construction, outer-loop setup and result checking, with one sample per scenario. Jump Master 0/14 unexpected outcomes, p50 1.697 ms, p95 3.188 ms. LocalDive 0/15 unexpected outcomes, p50 0.318 ms, p95 0.714 ms. The extra probe covers queued actions. These are harness timings only.

## Decision

Keep revision tracking and independent outcome checks shared across both candidates. Retain both for now. A single successful two-stage example is insufficient to choose an engine. Run a capable, authorized provider on the original seven one-step cases with matched settings, then compare the changing observations under the same verification contract. Keep the exact model, usage, cost and failures in the result. No credentials or live-screen upload are needed for the replay above. Native observation, model-driven recovery, interruption of a running process and selection of the production core remain open.
