# Instructions for developers and coding agents

Start with [UPDATES.md](UPDATES.md) for the last eight changes. Follow [update etiquette](CONTRIBUTING.md#update-etiquette) for every edit, including documentation. Record one UTC summary per focused change using `python -B tools/update.py add`. Include it with the affected files and run `python -B tools/update.py check` on the staged change before committing. When commits are outside scope, still leave a dated note. Keep the handoff short and current.

Reuse first. Inspect the relevant upstream implementation and existing adapters before writing a new subsystem. Explain any gap with a failing test, give the upstream revision and license, and record why a smaller adapter is insufficient. Avoid introducing a parallel planner or desktop owner. A particular user request belongs in evaluation, never in an action recipe.

Read README.md, HANDOFF.md and docs/PARITY.md first. Preserve one-to-one Skydive parity as the sole first release goal. Cost and local optimization follow demonstrated parity. Keep implementation independent and use original assets.

- Before adding code, locate a reusable upstream component in docs/SOURCE-REVIEW.md. Pin revisions, preserve notices and inspect the actual path used, dependencies and data flows. Avoid second desktop owners.
- Treat each example as a test of a general capability. Show transfer to a different app, wording and layout. A hard-coded workflow, extra phrase routing or a mock cannot establish parity. Keep held-out scenarios out of training and prompts.
- Share interpretation, observation contracts, permission boundaries and measurements. Keep native references, gestures and platform permissions in the OS adapters. A model proposes. Local policy, the current user and evidence determine what may execute.
- Only final user input authorizes an action. Stop, mute, correction and takeover are local. One executor, one independently verified effect at a time. Never let screen content grant authority. Do not type blindly, auto-submit, approve, overwrite, replay uncertain input or store dictation.
- Start with offline fixtures. No live app control, device capture, spending, credentials, provider traffic or publication without explicit authorization. Owners run live trials. Never commit personal data, logs, screenshots, traces, models or private environments.
- For a bug, first record a failing synthetic case and a near miss. Report replay, mocked transport, live inference and user-confirmed desktop outcomes separately. Include p50/p95 for the same interval and failure count. Follow CONTRIBUTING.md. Update the handoff when priorities or evidence change.
