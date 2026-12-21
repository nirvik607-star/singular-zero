# G1 · Decision still open

Read the [source and fork review](../docs/SOURCE-REVIEW.md) for the patch register and [notices](../THIRD_PARTY.md) before importing code.

| Boundary | [Jump Master at 13159a7f](https://github.com/nadkilani/jump-master/tree/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad) | [LocalDive at d87c8bd6](https://github.com/harvestingmoon/localdive/tree/d87c8bd661049e81086d6fbfc3aeab831435d74d) |
| --- | --- | --- |
| Baseline | MIT. Freefall-derived desktop stack. Exact fork point unknown. Compare with [Freefall table source](https://github.com/fetw882/freefall/tree/9f5b93e08939096f24f5ef9637358421c5c2d7fe). | Apache 2.0. Compare with [LocalDive](https://github.com/EschatiaLabs/localdive). The fork adds bounded lookahead and fresh observations. |
| Integration | Windows WPF/.NET shell, Python worker, Rust client. Reuse the working boundary if possible. Assess Windows job lifetime and Mac client differences. | Python agent with pluggable model and executor. Audit native dependencies of exactly one platform driver. Retain a single desktop owner. |
| Model data | Task, history, screen and element context. Audit provider selection, frame masks and any telemetry. Never start a stock worker on a real desktop for comparison. | Instructions, conversation, screenshots or tool observations. Check endpoint configuration, JSON and native tool calling separately. Keep the model away from credentials. |
| Controls | Review sequence and stable range, masking and acknowledgment tracking. Check cancel during a pending worker, OS takeover, screen remap and stale approval. | Queue invalidation after failure is useful. Test cancellation during inference and invalidate all plans after target drift, even with an apparently valid queued step. |
| Why keep testing | Integrated client, review and guide mechanisms could eliminate substantial work. | Portable seams and limited lookahead could reduce round trips and avoid reimplementing platform surfaces. |
| Remaining cost | More build systems and a heavier platform boundary. Inspect provider transports, packaging and permissions before adopting the stack. | More integration work around native input, safety, actual state checks and interruption. Verify base revision and transitive licenses before adoption. |

Only the context and parser extracts are bundled. The offline harness uses Python's standard library. Dependency locks, transitive licenses, full agent buildability, actual cancellation behavior and provider parity are **unverified**. Do not infer source-level model independence or safety from the extracted prompts.

Next compare both intact loops in a disposable context with synthetic current frames, no device access or credentials, a recording-only executor and deterministic provider stub. Validate the boundary, then use a separately authorized model. Reject any candidate that needs concurrent desktop owners, unreviewed outbound data, arbitrary model-generated code execution, blind retries or an uninterruptible action queue.
