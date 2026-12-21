# Continue development here

Read [the rolling UTC record](UPDATES.md) first. The [paired provider runner](docs/PROVIDERS.md#paired-comparison) is ready for authorized synthetic trials. Treat the local baseline, simulated results and paid provider evidence separately. Consult [the architecture tests](evaluation/pressure-tests.md) before picking a core or building a model.

Read [the release target](docs/PARITY.md) before changing code. The core question is whether an AI can select the right desktop operation from current evidence across unfamiliar contexts. Early work optimized the interpreter of particular commands. That produced good parser scores even when people saw the wrong outcome. Keep the Windows bar available as a reference while comparing existing agents.

## Where we stopped

- The Windows path is `Zero.cmd → main.py --bar → Bar(Studio) → voice.py → finish_phrase → local routing → target.py`. Read [the evidence map](evaluation/baseline.md). The known successful foreground and dictation trials belong to earlier private builds. Fresh installs have not been verified with live speech.
- A request to see the desktop's open windows produced a numbered list. The person wanted the system's native overview. Treat this as a semantic and visual outcome test. Do not add a phrase-to-shortcut mapping. Require the planner to choose a native operation given the OS and current capabilities. Inspect the resulting state independently.
- Offscreen tests cover the current preview. Two open requirements from earlier design tests remain red conceptually. The live bar must reach a real planner without falling through to its legacy parser, and a pending plan must lose authority on correction, takeover or a changed target. Only the isolated comparison currently checks proposal binding.
- The [outer-loop comparison](evaluation/loop-results.md) now exercises both upstream stepping methods with synthetic frames and recording-only tools. Both contexts missed five of seven one-step cases. LocalDive completed one two-stage synthetic case with Gemma. Neither complete desktop controller has run. Keep both candidates under consideration.

## Next three pull requests

1. **Shared inference**. Review [candidate boundaries](evaluation/candidates.md) and [results](evaluation/loop-results.md). Run the same two contexts on one authorized capable model, recording exact model ID, configuration, time, token counts, failures and cost. Extend the recorder comparison with equivalent verifier inputs and more of each stock decision path. Keep the disabled-planner regression. A specific site or app must never be an action name.
2. **Mac and Windows observation**, in parallel. Start with a disposable view containing two panes with repeated labels, a secure field, a transient overlay and a layout change. Add fixture builders on both platforms and compare their normalized outputs. Keep the OS reference locally. Redact before serialization. Add a target revision that changes on cover, reveal and focus changes even when geometry returns to its previous value.
3. **Closed-loop simulation**. Run a full candidate against a changing fake desktop. Separate actions from independent observations. Model a no-op, successful change, unexpected dialog, stale control and interrupted write. Stop on an uncertain effect. Use the results to choose a core and document rejected alternatives. Only then wire the winner behind a reversible preview option and run user-led isolated trials.

Record new findings here and keep owner-only measurements private. Do not bring private project history, provider balances, live transcripts or binaries into the repository.
