# Singular Zero

[Latest UTC updates](UPDATES.md) · [Developer handoff](HANDOFF.md) · [Mac setup](macos/README.md) · [Windows setup](windows/README.md)

A voice and screen copilot for Windows and macOS. The first release target is **one-to-one parity with ChatGPT Skydive** across features, speed, interaction, appearance and feel. Zero is an independent project. Parity is a goal, and the current build falls well short.

Describe a result in ordinary language. Zero should understand the current desktop, decide how to accomplish it, work across apps, verify changes and yield instantly when interrupted. It should be just as useful when you ask it to show you how. New wording, a different website or an unfamiliar creative tool should work without adding a recipe.

**Build fidelity first.** Use as much capable AI as authorized to establish the reference experience. Once parity is demonstrated, reduce cost and resource use while retaining that experience. The eventual goal is roughly 80–90% or more of the coding work available directly on a $20 monthly plan, with little or no extra inference spend. See [acceptance criteria](docs/PARITY.md).

## Start here

1. Read [the handoff](HANDOFF.md) and [agent instructions](AGENTS.md). The first shared problem is choosing a grounded action from a goal and a changing desktop.
2. From the repository root with Python 3.12, run the commands below. On macOS use `python3` if necessary. No packages, accounts, screen access or microphone required.

```sh
python -B -m unittest discover -s tests
python -B -m evaluation.compare --case correction
python -B -m evaluation.loop_trial
```

The second command prints both model inputs. The third runs both outer loops on scripted changes with an in-memory recorder. Both default to **no inference**. See [single-step results](evaluation/baseline.md), [changing-screen results](evaluation/loop-results.md) and [opt-in model instructions](docs/PROVIDERS.md).

For an authorized hosted comparison, use the [paired Gemini or OpenAI trial](docs/PROVIDERS.md#paired-comparison). Read [what would change our architecture decision](evaluation/pressure-tests.md) before spending credits or training a local model.

| Area | Current status | First contribution |
| --- | --- | --- |
| [Windows](windows/README.md) | 1221.6 preview with local voice, limited routing and guarded execution. Bring your own voice assets. | Translate a fabricated UI Automation tree into the shared table and prove stale references fail. |
| [macOS](macos/README.md) | Read-only Swift inventory and synthetic smoke test. No desktop controller yet. | Translate a fabricated Accessibility tree, then compare on a disposable local app. |
| [Shared](evaluation/contracts.md) | Proposal comparison, independent of both desktops. No actuator. | Compare stronger models against the identical tasks and extend to changing observations. |

Use one repo, one main branch and small cross-platform pull requests. [Contribution guide](CONTRIBUTING.md) · [Candidate audits](evaluation/candidates.md) · [Fork survey](docs/SOURCE-REVIEW.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY.md).

The original source is publicly visible. No general open-source license has been selected for it yet. Third-party files retain their licenses.
