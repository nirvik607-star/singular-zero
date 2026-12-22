# Run one model comparison

From the root, inspect the exact invented task first.

```sh
python3 -B -m evaluation.compare --adapter jump --case browser
```

The default prints prompts locally. In the examples below, use the same Python interpreter. Choose one provider and a **text model ID available to your account**. Review the current fee, quota, expiry and credit balance in your provider's console. Use your own restricted project key in a temporary environment variable via a secure local secret manager. Never paste it in chat or put it in the repository.

| CLI name | Variable | Check before use |
| --- | --- | --- |
| gemini | GEMINI_API_KEY | **Active Dec 2026 tiers** ([ADR-004](adr/ADR-004.md), [RESEARCH-2026-12-22.md](RESEARCH-2026-12-22.md)): `gemini-3.5-flash-lite` (`$0.30/$2.50` `[VENDOR]`, fast triage), `gemini-helium` (`$1.50/$7.50/$0.075` cache `[VENDOR]`, default planner replacing `gemini-3.8-flash`), `gemini-4-neon` (`$3.00/$15.00/$0.15` cache `[VENDOR]`, escalation, **no Free Tier**). `gemini-4-argon` retired `2026-12-15` → Carbon (`$4/$20`). Paid Cloud Billing is mandatory for zero-training privacy `[VENDOR]`. Legacy `evaluation/providers.py` may still default to `gemini-3.8-flash` until `PR-04` lands. |
| openai | OPENAI_API_KEY | [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart) and [API billing](https://platform.openai.com/settings/organization/billing/overview). Verify the organization that owns the key. |
| anthropic | ANTHROPIC_API_KEY | [Messages API](https://platform.claude.com/docs/en/api/messages/create) and [Claude credit eligibility](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans). Check Settings → Billing and confirm any claimed credit in the Console. The price of a subscription alone does not establish a balance. |
| nim | NVIDIA_API_KEY | [NVIDIA hosted chat completions](https://docs.api.nvidia.com/nim/reference/llm-apis). Verify entitlement, supported model, terms and limits. |

## Upcoming pricing cliffs & adapter controls (`ADR-002`, `ADR-004`)

- **`2027-01-01` (2× jump):** `gemini-3.8-flash` doubles from `$0.75/$3.75` → **`$1.50/$7.50`** per 1M tokens `[VENDOR]`. Migrate defaults to `gemini-helium` / `gemini-3.5-flash-lite` before this date.
- **`2027-01-12` (cache-write fee):** Gemini 4 implicit cache writes become **`1.25×` base input** (5-min minimum TTL; `0.05×` cached reads) `[VENDOR]`. Use static-prefix separation for repeated context and enable **`cache_write_opt_out`** on single-turn/high-entropy unique calls.
- **`SpendLedger` & telemetry:** Track every call locally with `cachedContentTokenCount`, `thinkingLevel`, and Search Grounding usage (`5k/mo` free, `$14/1k`, `1,500 RPD` cap `[VENDOR]`). Google AI Pro `$10/mo` API credits require a Prepay paid balance `> $0`, and Live API billing cutoffs lag ~10 minutes `[VERIFIED_LIVE]`.
- **Multi-provider plug-in:** Keep one thin transport contract across Gemini, OpenAI, Anthropic, NIM, and local `llama.cpp` — single BYOK key, zero vendor-subscription lock-in.

For example, replace MODEL_ID before running this **potentially billable** request. The flag authorizes just one case and one adapter. Repeat manually with localdive to compare.

```sh
python3 -B -m evaluation.compare --adapter jump --case browser --provider openai --model MODEL_ID --allow-paid
```

The hosted path uses fixed HTTPS endpoints, no redirects or retries, a 30-second socket timeout and an output limit of 512 tokens for Gemini or 256 for the other adapters. OpenAI uses Responses with storage disabled. Provider retention terms still apply. A timeout can still be billed. No automatic fallback or account spending cap is implemented in the current CLI runner (planned via `SpendLedger` in `PR-03`). Only the fabricated task and context go to the selected provider. Transport tests use fakes. A small output allowance can truncate reasoning models. Use the console for definitive costs. Record model ID, date, tokens (`cachedContentTokenCount`, `thinkingLevel` when returned), timing and failure category without raw prompts or responses.

## Paired comparison

Use a trusted local terminal. These are separate, potentially billable alternatives. Choose **one**. The masked prompt is local. No key belongs in a command line, text file, chat, pull request or shared credential. Omit `--ask-key` only if the matching environment variable is already available.

```sh
python3 -B -m evaluation.paired --provider gemini --model gemini-helium --allow-paid --ask-key
python3 -B -m evaluation.paired --provider gemini --model gemini-3.5-flash-lite --allow-paid --ask-key
python3 -B -m evaluation.paired --provider openai --model MODEL_ID --allow-paid --ask-key
```

*(Note: verify `PR-04` has updated the model allow-list in `evaluation/providers.py` before running `gemini-helium` or `gemini-3.5-flash-lite`; `gemini-3.8-flash` doubles in price on `2027-01-01` `[VENDOR]`.)*

This runs seven single-step cases on both contexts, alternating who goes first, then the changing audio scene on both loops. At most 18 calls, spaced 13 seconds apart. No retry, failover or live app access. The first provider error ends the run. Budget each project separately and inspect quota and billing before starting. A free-tier quota can run out, and an enabled billing account can incur charges. Never assume a key is a prepaid balance.

Each row reports model-request duration in milliseconds, excluding pacing. Compare p50/p95 and failures for single-step cases separately from the two-turn task and the UI latency a human experiences. The aggregate reports usage from successful responses. Google output counts include thought tokens once. The separate thinking count is a subset. The provider console remains authoritative for billing, including interrupted requests. Exit 0 means all synthetic goals matched, 1 means at least one task missed, 2 means an incomplete comparison. Never count partial results as a pass.

For an existing trusted local llama.cpp installation and compatible chat GGUF, the following runs both contexts on all cases. CPU inference, no downloads. Cold startup is included. The local output grammar differs from hosted free-form JSON, so compare adapters within each configuration.

```sh
python3 -B -m evaluation.compare --provider local --exe /path/to/llama-completion --model /path/to/model.gguf
```

The live Windows preview has no hosted planner. Authorizing these commands does not enable live screen upload or a subscription integration.
