# DeskDive PR A · macOS build and seam map

Proposed entry approach: keep DeskDive outside Zero. `integration/deskdive/PIN.json`
names the immutable commit and license; `integration/deskdive/fetch.py` clones
it into ignored `.runtime/deskdive` and copies Zero's portable test/fixtures
into that ignored checkout. No DeskDive source is committed to Zero. Pending
maintainer agreement on pin-plus-fetch versus submodule/vendoring.

## Toolchain recorded

| Item | Value |
| --- | --- |
| macOS | 26.6 (build 25G72), arm64, Apple M5 Pro |
| Xcode command line tools | Xcode 27.2 (27B52) |
| macOS SDK | 27.2 (MacOSX SDK at Xcode default path) |
| Rust | rustc 1.100.1 (20ddd0171 2026-11-25), cargo 1.100.1 (Homebrew bottle) |
| Python for Zero checks | 3.11.5 (no Python 3.12 installed on this Mac) |

Issue #3 prints the DeskDive commit as `49f84c1a414c021e6101989fbe41b88480428e`
(38 hex characters). GitHub resolves prefix `49f84c1` to the full 40-character
commit `49f84c1a414c021e6101989fbe41bdb88480428e` (2026-12-21). That full SHA
is pinned in `PIN.json` and verified as `HEAD` after fetch.

## Commands and results

Run from the Zero root unless noted:

```sh
python3 -B integration/deskdive/fetch.py
cd .runtime/deskdive
cargo build --locked
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo test --locked --test zero_loop_suite
```

| Step | Result | Wall time |
| --- | --- | --- |
| `fetch.py` first run | cloned pinned commit into ignored `.runtime/deskdive` | about 8 s |
| `fetch.py` second run | reused same HEAD, reinstalled test copies | under 1 s |
| `cargo build --locked` | success, no warnings/errors | 38.96 s |
| `cargo clippy --locked --all-targets -- -D warnings` | success, no warnings | 14.30 s |
| `cargo test --locked` | upstream alone: 57 binaries, 1348 passed, 0 failed, 11 ignored; with Zero suite copied: 58 binaries, 1356 passed, 0 failed, 11 ignored | 95.12 s (upstream), 56 s (warm full run with Zero suite) |
| `cargo test --locked --test zero_loop_suite` | 8 passed, 0 failed | 3.34 s |

The 11 ignored upstream tests are opt-in/live checks in DeskDive's own suite,
not run here. No Screen Recording, Accessibility, microphone or provider
credentials were used.

## Seam map

| Seam | Path | Used for |
| --- | --- | --- |
| Control owner and single-writer loop | `src/control/owner.rs`, `src/control/owner/{session,dialogue,review,admission,authority,feedback}.rs` | Whole prompt/tool/observation/Stop lifecycle |
| Fake desktop | `src/desktop/fake.rs` (`FakeDesktop`), `src/desktop/driver.rs` (`impl DesktopBackend for D: Driver`) | Records typed primitives and serves in-memory observations |
| Shared test doubles and scripted brain channel | `tests/control_support.rs` (`Harness`, `config`, `envelope`) | Fake overlay/audio/brain/motor/verify and recorded brain inputs; test uses `Harness` channels as a scripted brain |
| Gemini HTTP + bounded request/usage | `src/models/brain/gemini_http.rs`, `src/models/exchange/bounded.rs` | Loopback HTTP scripted replies for duplicate call IDs and missing/present usage |
| Upstream Gemini signed-call HTTP test | `tests/models_brain_suite.rs::gemini_http_preserves_signed_calls_and_sends_only_the_current_frame` | Reference pattern for signed calls, loopback server and usage |
| Upstream stop/cancel tests | `tests/control_suite.rs::{brain_stop_and_cancel_preempt_a_held_actuator, terminal_stop_during_an_inflight_job_is_stopped, stop_during_client_post_click_capture_returns_non_retryable_receipt}`; `tests/issue1_gemini_suite.rs` cancel tests | References for Stop during held action/review and no late effect |
| Zero portable suite | `integration/deskdive/zero_loop_suite.rs` copied to `.runtime/deskdive/tests/zero_loop_suite.rs`, fixtures under `.runtime/deskdive/tests/fixtures/deskdive_zero/` | Full loop and six failure cases with near misses |

The same `cargo test --locked --test zero_loop_suite` command is intended for
Windows against the same pinned tree; only `FakeDesktop`, in-process doubles
and a localhost TCP listener are used.

## Blocker/gap recorded

**Missing Gemini usage is not explicitly marked unknown by pinned DeskDive.**
A loopback Gemini HTTP reply with no `usageMetadata` produces zero
`Brain::usage()` tokens; pinned `Usage` has no missing-usage flag, so an owner
would not emit an explicit unknown-usage record unless another usage counter
changed. The portable test asserts the actual pin behavior: no fabricated
tokens (`input=0`, `output=0`) and, for an unknown model, a
`UsageRecord::from_brain_usage` quote of `micro_usd=None` / `format_cost` =
`Unknown`. The near-miss reply with usage counts `7` input and `3` output
exactly. Making missing usage an explicit `unknown` flag is a shared-engine
change and was not patched in PR A.

No build blocker on this Mac. Rust was absent at first and was installed with
Homebrew (`rust 1.100.1`); Python 3.12 was unavailable, so Zero's Python checks
used 3.11.5. Real macOS permissions, native input and provider traffic remain
outside PR A.
