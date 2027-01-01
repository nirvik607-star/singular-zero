# DeskDive Prompt, Status and Stop contract

Pinned source: `49f84c1a414c021e6101989fbe41bdb88480428e`. Source references
below are read-only inspection plus loopback/fake-desktop tests; no daemon,
native backend or provider was run live.

## IPC v2 surface

`src/daemon/ipc.rs` defines `IpcWireRequest { protocol_version: u32, request }`
over a local Unix socket (0700 dir) on macOS/Linux or current-user Named Pipe
on Windows. `IPC_PROTOCOL_VERSION` is 2 (`src/host/mod.rs`). Wire framing is a
big-endian `u32` length plus MessagePack; responses may include screenshots.
Approvals and credentials never travel as approval messages over IPC.

Minimal Zero-relevant requests:

| Request | Server handling | Response |
| --- | --- | --- |
| `Prompt { text }` | `DaemonServer::dispatch` → `run_prompt(GrantOwner::Cli, text)` (`src/daemon/server.rs`) | `CommandOutcome` terminal result if accepted; otherwise `Error` with code such as `brain_disabled`, `empty_prompt`, `blocked`, `session_busy`, or `Busy { owner }` |
| `Status` / `StatusCurrent` | `DaemonServer::status()` (`src/daemon/server.rs`) | `DaemonStatus` containing `session: ControlStatus`, `grant_owner`, `settings`, `active_route`, `active_jobs`, `instance`, recording/watch fields |
| `Stop` | `DaemonServer::stop()` → `control.stop()`, cancel active uplink job, cancel visual replay | `Accepted` (or error) |

`ControlStatus` (`src/control/mod.rs`) carries `state`, `session_id`,
`generation_id`, `scene_revision`, `observation_id`, `next_seq`, `review_id`,
`execution_epoch`, optional `grant_owner` and optional `pause_cause`.
`SessionState` values: `ready`, `listening`, `running`, `paused`, `editing`,
`reviewing`, `terminated`.

## What `Prompt` guarantees

`run_prompt` checks empty text, disabled brain (`brain_disabled`), acquires the
CLI grant, rejects paused/terminated (`blocked`) and running/reviewing/editing
(`session_busy`), then spawns `command_with_origin(origin, text)` while holding
the grant and awaits the terminal `CommandOutcome` (`completed`, `planned`,
`applied_unverified`, `cancelled`, `failed`, `stopped`). Dropping a client
connection does not drop the grant or stop an already executing turn. Wire
prompts are stamped as `CommandOrigin::Cli`; they cannot approve desktop
reviews or credentials.

## What `Stop` guarantees

`DaemonServer::stop()` calls `control.stop()`; owner `interrupt(Terminated)`
(`src/control/owner/session.rs`) revokes authority/grant, retires the
generation (so old envelopes are stale), increments scene revision, clears
pending review/observation/annotations, cancels the active job, releases all
desktop inputs, flushes playback/audio, and records `CommandOutcome::Stopped`
for the grant holder. A terminated generation does not execute proposals sent
later. On the pinned engine, the portable test verifies a delayed brain reply
produced no recorded primitive after Stop and the generation increased. Real
native driver cancellation/release still needs an owner-run check.

`deskdive session stop` sends this `Stop` request. `deskdive daemon stop` is
different: it sends `Shutdown` and asks the resident daemon process to exit.

## CLI trace: sending text to an already-running daemon

There is **no** `deskdive session prompt` CLI subcommand. `SessionCommand`
contains only `status|reset|pause|resume|stop` actions
(`src/cli/mod.rs`; `dispatch_session` maps status to `StatusCurrent`, stop to
`Stop`, etc.).

The command that sends `Prompt { text }` through IPC to an already-running
daemon is:

```sh
deskdive run --prompt "TEXT" [--text-only] [--json]
```

Flow in `src/main.rs`: `IpcHost::attach(LocalIpcClient)` checks status first.
If a daemon answers, `Command::Run { prompt, .. }` enters
`interactive::attached(host, prompt)`, which prints attached status and sends
`IpcRequest::Prompt { text }` for each line, waiting for the terminal response,
then continues until `quit` or stdin EOF. `--dev` is refused while attached.
If no daemon answers with NotFound/ConnectionRefused, `run --prompt` launches a
standalone session with its own owner; it does **not** attach to or control a
running daemon. `--headless` hides HUD/uses conversation-only standalone
setup; attached runs still use the resident daemon.

For a thin Zero client, preferred minimal surface:

1. Send finished text via the same IPC v2 `Prompt { text }` request (or pipe
   one prompt to `deskdive run --prompt TEXT` with stdin closed); never send
   per-step approvals.
2. Show status from `deskdive session status --json` (or
   `deskdive daemon status --json`; both read `StatusCurrent` and expose
   `session.state` / counters) with short polling, never as authority.
3. Send local stop via `deskdive session stop --json` (or IPC `Stop`); keep it
   independent of provider/network responses.

Zero's own planner/executor is not used for this path; DeskDive remains the
only planner, owner and desktop driver. No Zero client code is added in PR A;
this section defines the contract for the follow-up client branch.
