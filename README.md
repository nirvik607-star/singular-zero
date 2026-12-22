# Singular Zero

[Latest UTC updates](UPDATES.md) · [Developer handoff](HANDOFF.md) · [2026-12-22 Research](docs/RESEARCH-2026-12-22.md) · [Suggested Master Plan](docs/PLAN-2026-12-22.md) · [ADRs](docs/adr/ADR-000.md) · [Windows setup](windows/README.md) · [Mac setup](macos/README.md)

An independent, open-source voice-and-screen desktop copilot for Windows 11 and macOS. **Milestone 1** is one-to-one parity with ChatGPT Skydive; **Release 1+** targets surpassing Skydive and existing open alternatives on reliability, real-world speed, trust/reversibility, and cost (`$0.00/hr` idle, targeting `<$0.10–$0.15/hr` active steady-state `[PROJECTION]` — pluggable with a single Gemini API key or OpenAI, Anthropic, or local models). See [the living suggested plan](docs/PLAN-2026-12-22.md) (proposed 2026-12-22 UTC, not set in stone) and [acceptance criteria](docs/PARITY.md).

## How Zero differs from video-streaming copilots

Rather than continuously streaming full-screen video and audio to a cloud endpoint, Zero keeps sensing, safety, interruption, and execution local (`$0.00/hr` idle) and drip-feeds structured screen deltas to the model:

- **Tri-modal perception & delta prompt compiler (`zero_core/scenes.py`, `changes.py`, `delta_prompt.py`):** Captures native accessibility structure (`oriel v0.1.3` on Windows 11, `agent-desktop 821a25e` on macOS), computes compact structural deltas with clean-room motion suppression, keeps a byte-identical static prefix to hit `0.05×` implicit cache reads, attaches a targeted ROI crop *only* when accessibility is sparse (`inventory_complete=false`), and prunes older visual crops (`Veilrig` pattern).
- **Drip-fed R0–R4 intelligence & `SpendLedger` (`zero_core/planner.py`, `spend.py`):** Routes routine/compiled tasks locally at `R0` (`$0.00`), fast semantic turns to `R2` (`gemini-3.5-flash-lite`), multi-step micro-plans & ROI crops to `R3` (`gemini-helium`), and rare hard recoveries to `R4` (`gemini-4-neon` with Jan 12, 2027 `cache_write_opt_out=True`), enforcing pre-request dollar caps, `max_retries=0`, and a 20% safety buffer.
- **Human-speed precondition-bound micro-plans & skill cache (`zero_core/executor.py`, `skills.py`, `revisions.py`):** Runs 1–6 step micro-plans locally through one `SingleExecutor`, re-checking monotonic `Revisions` tickets (`STALE_REF_CROSS_WINDOW`), `Esc×2`/physical takeover, and semantic preconditions before every step. Ships **zero** hardcoded app recipes; optional user-owned skills compile locally only after `k` verified successes and auto-fallback on layout drift.
- **Trust without babysitting (`zero_core/provdom.py`, `undo.py`, `telemetry.py`):** Structural ProvDOM prompt-injection firewall, instant `<100 ms` `$0` `UndoLedger`, 45 s Cancel-focused gate for irreversible external actions, fail-closed Incognito/password masking, and content-free JSONL telemetry.

## Start here (offline, zero keys or permissions)

From the repository root with Python 3.12, run:

```sh
python3 -B -m unittest discover -s tests
python3 -B -m evaluation.loop_trial
python3 -B -m evaluation.suite_v1
python3 -B -m zero_core.app --dry-run
python3 -B -m zero_core.app --doctor
python3 -B tools/check_repo.py
```

Every command above runs completely offline (`network_calls=0`, `desktop_mutations=0`). For authorized hosted comparisons or Stage 0 owner trials with your Gemini (or OpenAI/Anthropic/local) key, see [docs/PROVIDERS.md](docs/PROVIDERS.md) and [HANDOFF.md](HANDOFF.md).

| Area | Current status | Next owner / contributor step |
| --- | --- | --- |
| [Shared Core](zero_core/executor.py) | Thin `zero_core` (`~2,150/2,500 LOC`): `Revisions`, `Scene`, `DeltaPromptCompiler`, `ProvDOM`, `SpendLedger`, `DripFeedRouter`, `SingleExecutor`, `UndoLedger`, `SkillCache`, `TelemetryLog`, CLI (`app.py`). `12/12` offline `[REPLAY]` suite green. | Run authorized paired Gemini trial (`helium` / `3.5-flash-lite`) and Stage 0 live proof. |
| [Windows](windows/README.md) | Stage 0 `windows/adapter/` (`oriel v0.1.3` wrapper, Win32 click-through overlay, clean `doctor_v2`). Legacy 1221.6 preview frozen under `windows/preview_1221_6/` (offscreen-tested). | Verify `oriel v0.1.3` `SHA256SUMS` + Smart App Control; run owner Notepad/Calc/Edge trial. |
| [macOS](macos/README.md) | Read-only Swift inventory (`Observe.swift`) + Stage 0 `macos/adapter/agent_desktop_adapter.py` (`agent-desktop 821a25e`, echo-paced readback). PR #1 triaged for split/rebase. | Merge split PR #1 Swift fixtures; verify `agent-desktop` against disposable `FixtureApp`. |

Use one repo, one `main` branch, and small cross-platform pull requests. [Contribution guide](CONTRIBUTING.md) · [Candidate audits](evaluation/candidates.md) · [Source review](docs/SOURCE-REVIEW.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY.md).

Licensed under the [Apache License 2.0](LICENSE). Third-party files and pinned upstream dependencies retain their respective licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).
