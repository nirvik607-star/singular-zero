# G1 · Decision still open

Read the [source and fork review](../docs/SOURCE-REVIEW.md), [2026-12-22 research archive](../docs/RESEARCH-2026-12-22.md), [proposed plan](../docs/PLAN-2026-12-22.md), and [notices](../THIRD_PARTY.md) before importing code.

## Proposed Stage 0 platform & observation stack ([ADR-001](../docs/adr/ADR-001.md))

| Layer | Selected candidate (proposed) | Pinned revision & license | Key reason / safety gate |
| --- | --- | --- | --- |
| Windows UIA executor/observer | [`YordiLorenzo/oriel`](https://github.com/YordiLorenzo/oriel) | `v0.1.3` (`d2f3962a05f8db0299417bb115dea4e94cf28450`), Apache-2.0 `[VERIFIED_LIVE]` | `<200 KB`, `AutoSetFocus=off`, 2 ms act / 21 ms tree / 44 ms act+diff, 63% WAA at `$38`/run `[AUTHOR_BENCH]`. Fixes v0.1.0–v0.1.2 `launch` `.bat`/`.cmd`/shortcut bypass `[VERIFIED_LIVE]`. Verify `SHA256SUMS` + `gh attestation verify`. |
| macOS AX executor/observer | [`vercel-labs/agent-desktop`](https://github.com/vercel-labs/agent-desktop) | `821a25e67d49bfb8824e643903a27dde4c418dae`, Apache-2.0 `[VERIFIED_LIVE]` | Echo-paced typing readback + `details.typing` (`76cee7d`). Evaluate HEAD cursor-overlay separately. |
| Window-layout lease & ROI crops | [`microsoft/Hybrid-Computer-Use`](https://github.com/microsoft/Hybrid-Computer-Use) | HEAD `3dce91a97018837ea4bf5522924e6851ec2cb4a0`, **MIT** `[VERIFIED_LIVE]` | `CREATE_NO_WINDOW`, live window-layout lease, `inventory_complete=false` hang detection. Single desktop owner enforced. |
| Browser connectors | Playwright + MV3 consent ext + Stagehand (`localBrowser` only) + Firefox IA2 `use_dom` | Apache-2.0 / MIT `[VERIFIED_LIVE]` | Connector-first before desktop pixels; no cloud keys (`BROWSERBASE_API_KEY` forbidden). |
| Excluded / quarantined | `trycua/cua` `Spaces` & `libs/cua-driver-bench` (FSL-1.1-MIT); `espeak-ng` (GPL-3.0-or-later); `Windows-MCP` (14,034 ms `[RESEARCH_REPORTED]`); `Windows-Use` (unrestricted PowerShell) | Excluded `[VERIFIED_LIVE]` | Strict licensing and safety boundaries. |

## G1 synthetic decision-loop harness candidates

| Boundary | [Jump Master at 13159a7f](https://github.com/nadkilani/jump-master/tree/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad) | [LocalDive at d87c8bd6](https://github.com/harvestingmoon/localdive/tree/d87c8bd661049e81086d6fbfc3aeab831435d74d) |
| --- | --- | --- |
| Baseline | MIT. Freefall-derived desktop stack. Live diff `05f00eb4..13159a7f` = 0 changed files `[VERIFIED_LIVE]`. Compare with [Freefall table source](https://github.com/fetw882/freefall/tree/9f5b93e08939096f24f5ef9637358421c5c2d7fe). | Apache 2.0. Compare with [LocalDive](https://github.com/EschatiaLabs/localdive). The fork adds bounded lookahead and fresh observations. |
| Integration | Windows WPF/.NET shell, Python worker, Rust client. Reuse the working boundary if possible. Assess Windows job lifetime and Mac client differences. | Python agent with pluggable model and executor. Audit native dependencies of exactly one platform driver. Retain a single desktop owner. |
| Model data | Task, history, screen and element context. Note 1.73M-token postmortem on `gemini-3.8-live` 131k limit `[RESEARCH_REPORTED]`; add synthetic rollover probe before live runs. | Instructions, conversation, screenshots or tool observations. Check endpoint configuration, JSON and native tool calling separately. Keep the model away from credentials. |
| Controls | Review sequence and stable range, masking and acknowledgment tracking. Check cancel during a pending worker, OS takeover, screen remap and stale approval. | Queue invalidation after failure is useful. Test cancellation during inference and invalidate all plans after target drift, even with an apparently valid queued step. |
| Why keep testing | Integrated client, review and guide mechanisms could eliminate substantial work. | Portable seams and limited lookahead could reduce round trips and avoid reimplementing platform surfaces. |
| Remaining cost | More build systems and a heavier platform boundary. Inspect provider transports, packaging and permissions before adopting the stack. | More integration work around native input, safety, actual state checks and interruption. Verify base revision and transitive licenses before adoption. |

The context, parser and outer-loop extracts are bundled. The offline harness uses Python's standard library. Dependency locks, transitive licenses, full agent buildability, actual cancellation behavior and provider parity are **unverified**. Do not infer source-level model independence or safety from the extracted prompts.

The [first outer-loop trials](loop-results.md) use both deterministic replies and local model inference. Next compare more of the stock internals with equivalent verification and a stronger authorized model (`gemini-helium`, `gemini-3.5-flash-lite`, `gemini-4-neon` per [PROVIDERS.md](../docs/PROVIDERS.md)). Reject any candidate that needs concurrent desktop owners, unreviewed outbound data, arbitrary model-generated code execution, blind retries or an uninterruptible action queue.
