# Continue development here

Read [UPDATES.md](UPDATES.md) first, then [the 2026-12-22 research archive](docs/RESEARCH-2026-12-22.md), [the suggested master plan](docs/PLAN-2026-12-22.md) (a living proposal, not set in stone), and [ADR-000](docs/adr/ADR-000.md)–[ADR-007](docs/adr/ADR-007.md). Treat `[REPLAY]`, `[MOCK]`, `[LIVE_API]`, `[LOCAL_MODEL]`, `[REAL_MIC]`, and `[USER_CONFIRMED]` results separately.

## Current verified state (2026-12-22 UTC)

- **Governance, CI & License:** Root `Apache-2.0` [LICENSE](LICENSE) added; `.github/workflows/check.yml` active (4 jobs: `contracts`, multi-commit `update-etiquette`, `windows-offscreen`, `macos-fixtures`); `tools/check_repo.py` enforces 0 broken links, `zero_core/` `≤2,500 LOC`, forbidden binary/secret guards, and `THIRD_PARTY.md` attribution.
- **Legacy preview quarantined:** Windows 1221.6 preview moved cleanly to `windows/preview_1221_6/` (still runnable via `windows/Zero.cmd`, decoupled from Comet & personal `~/.lmstudio` path, 27/27 pure-Python tests green `[REPLAY]`). `assets/voice-manifest.json` pins voice assets (explicitly excluding GPL-3.0 `espeak-ng`).
- **Stage 0 novel core + adapters built (`[REPLAY]` / `[MOCK]` only — live trials still owner-run!):**
  - `zero_core/` (`~2,150/2,500 LOC`, stdlib only): monotonic `Revisions` (`STALE_REF_CROSS_WINDOW`), normalized `Scene`, `SceneDelta` + clean-room `MotionTracker`, `DeltaPromptCompiler` (byte-identical static prefix + structural deltas + `Veilrig` ROI pruning), `ProvDOM` injection firewall, `SpendLedger` (Jan 1/12 cliffs, 20% buffer, `max_retries=0`), `DripFeedRouter` (R0–R4 Gemini/OpenAI/Anthropic/local), `SingleExecutor` (1–6 step precondition-bound micro-plans), `UndoLedger`, `SkillCache` (zero shipped recipes), content-free `TelemetryLog`, and `zero_core.app` CLI.
  - Platform adapters: `windows/adapter/oriel_adapter.py` (`oriel v0.1.3` SHA-256 verified, `launch` hardened, `Esc×2`, Win32 click-through overlay, clean `doctor_v2`) and `macos/adapter/agent_desktop_adapter.py` (`agent-desktop 821a25e`, echo-paced readback).
  - Offline checks green: `tests/` `77/77`, `evaluation.loop_trial` `0/14` + `0/15`, `evaluation.suite_v1` `12/12` (`0` unapproved mutations, `0` idle packets, Task 10 Undo / Task 11 Skill / Task 12 ProvDOM 0% injection compliance).
- PR #1 integrated. Native AX observations enter the shared scene, revision and delta contracts. The Swift preview tracks display origin and index. Mac input is still unverified.

## Immediate owner-run next steps (Pre-Flight → Stage 0 Live Proof)

1. **Pre-flight AI Studio & Smart App Control (~15 min):** Confirm Paid Cloud Billing (zero-training), `$5` cap, Prepay balance `>$0` (for `$10` AI Pro credit), RPM/TPM/RPD limits, and Win11 Smart App Control behavior on [`YordiLorenzo/oriel` `v0.1.3`](https://github.com/YordiLorenzo/oriel/releases/tag/v0.1.3) (`gh attestation verify oriel.exe -R YordiLorenzo/oriel` + `SHA256SUMS`).
2. **Paired Gemini baseline (`≤18` calls, `~$0.02`):** Run `python3 -B -m evaluation.paired --provider gemini --model gemini-helium --allow-paid --ask-key` (and compare `gemini-3.5-flash-lite`) before Jan 1, 2027 (`gemini-3.8-flash` doubles Jan 1).
3. **Stage 0 Live Win11 Proof (Days 1–2):** Run `python -B -m zero_core.app --doctor`, then isolated disposable Notepad / Calculator / Edge trial via `python -B -m zero_core.app --allow-live --desktop-adapter oriel --oriel-exe <path> --oriel-sums <path> --provider gemini --model gemini-helium --budget-usd 0.50 --ask-key --goal "..."`. Verify 10/10 at `≤5k` input tok/task, `SpendLedger` ±15% vs AI Studio, and instant `Esc×2`/takeover stop.
4. **Stage 1 Next PRs (after Stage 0 proof):** Merge rebased PR #1 Swift fixtures, wire cascaded voice worker (`Silero` + `Smart Turn v3` + `Parakeet v3 INT8` + GPL-free `Kokoro`), consent-scoped MV3 tab extension + isolated Playwright research desk, and run Tasks 1–9 live trial.

Keep private keys, live transcripts, screenshots, weights, and provider billing exports out of the repository.
