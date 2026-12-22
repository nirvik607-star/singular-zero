# Singular Zero

[Latest UTC updates](UPDATES.md) · [Developer handoff](HANDOFF.md) · [2026-12-22 Research](docs/RESEARCH-2026-12-22.md) · [Suggested Master Plan](docs/PLAN-2026-12-22.md) · [ADRs](docs/adr/ADR-000.md) · [Windows setup](windows/README.md) · [Mac setup](macos/README.md)

An independent, open-source voice-and-screen desktop copilot for Windows 11 and macOS. **Milestone 1** is one-to-one parity with ChatGPT Skydive; **Release 1+** targets surpassing Skydive and existing open alternatives on reliability, real-world speed, trust/reversibility, and cost (`$0.00/hr` idle, targeting `<$0.10–$0.15/hr` active steady-state `[PROJECTION]` — pluggable with a single Gemini API key or OpenAI, Anthropic, or local models). See [the living suggested plan](docs/PLAN-2026-12-22.md) (proposed 2026-12-22 UTC, not set in stone) and [acceptance criteria](docs/PARITY.md).

## Current state

[Windows setup](windows/README.md) opens an owner-reviewed Gemini trial. Local inspection,
optional one-shot speech, one approved text request and a separate approval for
each effect are distinct stages. No API call or screen capture on start.
The first enabled actions are window focus, semantic activation, scrolling
and empty-field typing. Native Mac observation is read-only.

See [the integration decisions](docs/INTEGRATION.md) for the real protocols,
remaining limitations, measurement plan and the longer-term design.
Streaming voice, persistent deltas, learned workflows, automatic cross-app
execution and a three-agent workspace are roadmap items.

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

| Area | Current state | Next evidence |
|---|---|---|
| Shared core | Bound plans, outcome checks, budget ledger and offline fixtures | Compare real outcomes against the owner's observations |
| [Windows](windows/README.md) | Pinned Oriel text interface with local review panel | Owner-run action and usage reconciliation |
| [Mac](macos/README.md) | Swift AX reader, guidance preview and shared normalization | Visual inspection and independent action policy review |

Use one repo, one `main` branch, and small cross-platform pull requests. [Contribution guide](CONTRIBUTING.md) · [Candidate audits](evaluation/candidates.md) · [Source review](docs/SOURCE-REVIEW.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY.md).

Licensed under the [Apache License 2.0](LICENSE). Third-party files and pinned upstream dependencies retain their respective licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).
