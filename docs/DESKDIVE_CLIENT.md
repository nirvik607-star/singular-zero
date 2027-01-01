# Zero's thin DeskDive client

`zero_core/deskdive_client.py` gives Zero the minimal local surface needed while
DeskDive remains the only planner, owner and desktop driver:

- `DeskDiveClient.status()` runs `deskdive session status --json` and returns
  only safe status fields (`state`, opaque `session_id`, generation/revision
  counters, observation id, active job count, grant owner, pause cause). It
  does not retain provider output or screen content.
- `DeskDiveClient.stop()` runs `deskdive session stop --json` and accepts only
  `"accepted"` (or legacy-shaped `{"accepted": true}`).
- `DeskDiveClient.prompt(text)` first verifies a daemon answers status, then
  runs `deskdive run --prompt TEXT --text-only --headless` with stdin closed.
  Closing stdin makes the attached interactive loop send the single prompt and
  exit when the turn settles; checking status first prevents `run --prompt`
  from silently starting a standalone owner/model when no daemon is running.
  Model stdout is deliberately not retained.

CLI:

```sh
python3 -B -m zero_core.deskdive_client status
python3 -B -m zero_core.deskdive_client stop
python3 -B -m zero_core.deskdive_client prompt "Describe the active window."
```

All invocations use fixed argument vectors, no shell, DEVNULL stdin and bounded
timeouts. Errors are categorised as unavailable (missing executable, exit 4),
timeout, command error (other non-zero exit) or protocol error (unexpected
JSON/stop response). The client never sends approvals, never reads credentials
and never touches the desktop directly.

## Why the CLI wrapper first

DeskDive PR #247 / v0.4.2 has no `session prompt` subcommand. `deskdive run
--prompt` attaches to a resident daemon when one answers status (sends IPC v2
`Prompt { text }`) and otherwise starts its own session. `session status|stop`
map directly to IPC `StatusCurrent` / `Stop`. Wrapping these documented CLI
commands keeps the Zero client standard-library-only and small, at the cost of
`prompt` returning process exit instead of a typed `CommandOutcome` and not
keeping model text. A follow-up can speak MessagePack IPC v2 directly if Zero
needs typed outcomes or streaming status; that codec is not added yet.

## Evidence and limits

Offline unit tests (`tests/test_deskdive_client.py`) use a fake runner and a
mocked default runner: exact argv, stdin/pipe/no-shell wiring, nested and
direct status parsing, active state, malformed JSON, exit-code categories,
blank prompts, daemon-down no-standalone behavior, sanitized stderr, explicit
stop acceptance and non-retention of prompt stdout. Measured n = 9 unit tests,
0 failures. No live DeskDive daemon, desktop permission, provider call, key or
real click/type was used. The live attached-prompt timing and typed outcome
behavior remain owner-run checks on macOS and Windows.
