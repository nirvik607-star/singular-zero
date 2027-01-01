# DeskDive integration (PR A · offline baseline)

Proposed approach (pending maintainer agreement): pin DeskDive, fetch the
pinned checkout into ignored `.runtime/deskdive`, and keep Zero's portable
tests/fixtures tracked under `integration/deskdive/`. DeskDive source is not
copied into Zero and its build is not part of Zero's startup.

- Pin: `lymvista/DeskDive` commit `49f84c1a414c021e6101989fbe41bdb88480428e`
  (upstream PR #247 / v0.4.2), license MIT OR Apache-2.0. Issue #3's printed
  SHA is 38 hex characters; see `BUILD-macOS.md` for the resolved full SHA.
- Fetch: `python3 -B integration/deskdive/fetch.py` (stdlib only; uses local
  `git`; default destination `.runtime/deskdive`, already ignored). It verifies
  `HEAD` equals the pin and copies `zero_loop_suite.rs` plus `fixtures/` into
  that ignored checkout without modifying upstream tracked files.
- Run portable suite:

```sh
python3 -B integration/deskdive/fetch.py
cd .runtime/deskdive
cargo test --locked --test zero_loop_suite
cargo clippy --locked --all-targets -- -D warnings
```

- Evidence and seam map: [`BUILD-macOS.md`](BUILD-macOS.md).
- Prompt/Status/Stop trace and minimal Zero client: [`CONTRACT.md`](CONTRACT.md).
- Portable inputs/expected outcomes: `fixtures/full_loop.json` and
  `fixtures/failure_cases.json`.

The suite uses `FakeDesktop`, `tests/control_support.rs` doubles, a scripted
brain channel, and loopback Gemini HTTP only. No provider traffic, credentials,
screen capture, accessibility permissions or native input are used. Full loop
and six failure cases each include a valid near miss. Known pinned gap:
missing Gemini usage is not explicitly flagged unknown; see `BUILD-macOS.md`.

Rollback: delete `integration/deskdive/` and remove its `UPDATES.md` row and
`THIRD_PARTY.md` entry; delete `.runtime/deskdive` if a local copy is unwanted.
Zero's existing startup path and tests are untouched by this integration.
