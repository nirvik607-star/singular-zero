# What the integration actually runs

The December research archive and eight architecture decisions explain the design through their citations. These are engineering decisions we can reconstruct from source. They give no access to another agent's private reasoning. This note supersedes the original launch instructions and distinguishes the operating trial from future architecture.

## Keep, adapt, challenge

| Decision | Source inspected | Integration and remaining constraint |
|---|---|---|
| Text instead of streamed pixels | Oriel [MCP server](https://github.com/YordiLorenzo/oriel/blob/71c7141d09ce7e3606c650580b809745d91a46c1/src/Mcp.cs) and [engine](https://github.com/YordiLorenzo/oriel/blob/71c7141d09ce7e3606c650580b809745d91a46c1/src/Engine.cs) | Use the actual initialize handshake, text envelope, selected window handle, stable IDs, invoke, set and text. No coordinate input from text rows. A changing list alone cannot verify scroll. Require movement of the same container's reported scroll percentage. |
| Verify text after writing | [agent-desktop at the reviewed revision](https://github.com/vercel-labs/agent-desktop/tree/821a25e67d49bfb8824e643903a27dde4c418dae) and Oriel's text operation | Retain the readback principle. Read the exact field before and after set, reject whitespace and nonempty drafts, refuse line breaks and never retry. A read and a write cannot be atomic across apps. Use disposable targets. No keyboard fallback. |
| Avoid obsolete decisions | [Dylan's Mac PR](https://github.com/nirvik607-star/singular-zero/pull/1) and [the earlier cover-and-reveal regression](../evaluation/loop-results.md) | Native Swift observations enter the shared scene contract. A review binds to an exact revision and window. Check again before an effect. Polling cannot detect every transition between observations. Next add native event invalidation. |
| Control spend | [Google model card](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) and [project limits](https://ai.google.dev/gemini-api/docs/rate-limits) | Use a stateless text request. No automatic escalation, live stream, judge or background task. One approved request can plan up to four separately approved steps. Keep the remaining steps only after proof and fresh target checks. A fresh compact table is necessary on new calls until the model has a reliable baseline for deltas. |
| Prevent false success | [Shared executor](../zero_core/executor.py) | Record action, observed effect and owner judgment separately. A generic button click may be unverified. No automatic USER_CONFIRMED label. In the offline suite a policy test can pass by correctly refusing to claim an effect. |

## Next experiments in order

1. Compare an owner-observed checkbox change in two unrelated applications. Verify the action, refusal on target change, and cancellation. Record unexpected effects separately. No microphone or API automation.
2. Use a disposable empty text field with a second nonempty field as the negative case. Compare what the owner sees to the readback. Measure the same interval for each run, report sample count and failures alongside p50 and p95. Reconcile the numeric usage report against the actual project. The local budget is an estimate per session and does not enforce an account-wide limit.
3. Prioritize a consent-scoped browser adapter that exposes the actual scroll container, viewport, canonical URL and source attributes. A screen label cannot establish project popularity. Require a shortlist and evidence about each subject before selection. Do not add a site-specific workflow.
4. Test an event-driven monitor that invalidates a plan on focus, modal or structural transitions. Evaluate targeted visual fallback for sparse apps only with consent. No screenshots are sent in this trial.
5. Compare the Mac native reader and real agent-desktop envelopes before enabling input. The upstream CLI uses nested trees and snapshot-specific refs. The legacy injected transport expects a flat fixture. Do not make the fixture a live actuator.

The research projections for daily throughput, cache hits and hardware remain unmeasured. Compare useful verified outcomes per dollar before adopting a different planner or training a new model.
