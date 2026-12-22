# Safe development

The preview can affect real windows. Run only one instance in a disposable environment. Keep the microphone muted around other people or media. Stop on any unintended effect. Never use real passwords, payment details or confidential screens for testing.

The default comparison prints fabricated prompts. Inspect the exact revision and fixtures before authorizing a provider call. Run untrusted contributions without credentials, desktop permissions or private model access. CI runs synthetic checks only. No pull request should require keys.

The legacy Windows diagnostic memory mapping (`windows/preview_1221_6/trial_trace.py`) is deprecated because it can expose recognized speech in a same-session mapping with incomplete filters. Leave it off except during an explicitly authorized isolated trial and never attach a trace to a public issue. Use `zero_core/telemetry.py` content-free JSONL telemetry instead (bounded categorical metadata, timings, token counts and cost; no screenshots, audio or raw transcripts). Do not commit or share `.runtime/` or `*.jsonl` traces.

Any live cloud provider call requires Paid Cloud Billing (so provider zero-training terms apply; never use Free Tier endpoints for desktop content). Route every live call through `SpendLedger` with `max_retries=0` and a 20% cap buffer so retries or billing lag cannot exhaust budgets silently. Treat all screen, DOM and accessibility text as untrusted data under the ProvDOM firewall: screen content may never grant execution authority, escalate permissions or override local user Stop/mute/takeover controls.

For a security concern use GitHub private vulnerability reporting if available, or ask the maintainer for a private channel without disclosing details. Never post an exploit, secret, private transcript or screenshot publicly. Revoke exposed credentials at their provider.
