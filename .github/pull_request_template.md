## What changed and why

Mention the shared mechanism and any upstream revision reused. Link the evidence or failing case.

## Checks

- [ ] Included the UTC update row with each focused change and checked it (`python -B tools/update.py check` or `--base <sha>` for multi-commit PRs).
- [ ] Passed `python -B tools/check_repo.py` (links, `zero_core/` LOC budget, forbidden artifacts, secrets, upstream attribution).
- [ ] Tagged every metric with provenance (`[REPLAY]`, `[MOCK]`, `[LIVE_API]`, `[LOCAL_MODEL]`, `[REAL_MIC]`, `[USER_CONFIRMED]`) and reported `n`, `p50`/`p95`, and failure count.
- [ ] Confirmed zero hardcoded app recipes or phrase-routed workflows (user-owned runtime compiled skills with precondition checks only per ADR-006).
- [ ] Updated `THIRD_PARTY.md` with pinned commit SHA and license for any added or modified upstream code.
- [ ] Listed remaining Mac or Windows work, risks and rollback.
- [ ] Reviewed changed files for credentials, private data and unlicensed content.
