//! Portable offline checks for Zero's DeskDive PR A.
//! Uses DeskDive's FakeDesktop, control_support doubles and loopback Gemini HTTP.
//! No provider traffic, credentials, screen capture or native input.
#[path = "control_support.rs"]
pub mod support;

use std::{
    net::SocketAddr,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    },
    time::Duration,
};

use deskdive::{
    control::{
        Action, CommandOrigin, CommandOutcome, ControlHandle, ControlStatus, Envelope, ResultMsg,
        SessionState, Update, start_control,
    },
    desktop::{
        CaptureRequest, DesktopBackend, DesktopError, FakeDesktop, MouseButton, NormPoint,
        Observation, Primitive, Receipt,
    },
    models::{
        BrainEvent, BrainInput, Ctx, ModelBundle, ModelError, NoopDecider, ProfileConfig, Target,
        brain,
    },
    telemetry::{UsageRecord, format_cost},
};
use futures::{
    StreamExt, TryStreamExt,
    future::BoxFuture,
    stream::{BoxStream, iter},
};
use serde_json::{Value, json};
use tokio::{
    io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader},
    net::TcpListener,
    time::{Instant, sleep, timeout},
};
use tokio_util::sync::CancellationToken;

use support::{Harness, config, envelope};

const FULL_LOOP: &str = include_str!("fixtures/deskdive_zero/full_loop.json");
const FAILURES: &str = include_str!("fixtures/deskdive_zero/failure_cases.json");

fn failures() -> Value {
    serde_json::from_str(FAILURES).unwrap()
}

fn point(value: &Value) -> NormPoint {
    let x = &value["x"];
    NormPoint {
        x: x.as_str().map_or_else(|| x.as_f64().unwrap(), |s| {
            assert_eq!(s, "nan");
            f64::NAN
        }),
        y: value["y"].as_f64().unwrap(),
    }
}

fn click(target: NormPoint) -> Update {
    Update::Ready(Action::Click {
        target: Target::Point(target),
        button: MouseButton::Left,
        count: 1,
    })
}

fn models(io: &Arc<Harness>) -> ModelBundle {
    ModelBundle {
        decider: Arc::new(NoopDecider),
        speech: io.clone(),
        brain: io.clone(),
        motor: io.clone(),
        verify: io.clone(),
        capabilities: io.capabilities,
    }
}

async fn control_with(
    desktop: Arc<dyn DesktopBackend>,
    io: &Arc<Harness>,
) -> ControlHandle {
    start_control(
        config(),
        desktop,
        io.clone(),
        Some(io.clone()),
        models(io),
    )
    .await
    .unwrap()
}

async fn until_inputs(io: &Harness, count: usize) {
    timeout(Duration::from_secs(2), async {
        while io.brain_inputs.lock().unwrap().len() < count {
            tokio::task::yield_now().await;
        }
    })
    .await
    .expect("brain input timed out");
}

fn sender(io: &Harness) -> futures::channel::mpsc::UnboundedSender<BrainEvent> {
    io.brains.lock().unwrap().last().unwrap().1.clone()
}

async fn send_update(
    io: &Harness,
    status: &ControlStatus,
    command_id: Option<&str>,
    update: Update,
) -> Envelope {
    let mut header = envelope(status);
    if let Some(id) = command_id {
        header.command_id = id.into();
    }
    sender(io)
        .unbounded_send(BrainEvent::Update {
            envelope: header.clone(),
            update,
        })
        .unwrap();
    header
}

async fn next_tool_result(io: &Harness, offset: usize) -> (String, ResultMsg) {
    timeout(Duration::from_secs(6), async {
        loop {
            let found = {
                let inputs = io.brain_inputs.lock().unwrap();
                inputs.iter().skip(offset).find_map(|input| match input {
                    BrainInput::ToolResult {
                        command_id, result,
                    } => Some((command_id.clone(), result.clone())),
                    _ => None,
                })
            };
            if let Some(found) = found {
                return found;
            }
            tokio::task::yield_now().await;
        }
    })
    .await
    .expect("tool result timed out")
}

async fn next_observation_id(io: &Harness, offset: usize) -> u64 {
    timeout(Duration::from_secs(2), async {
        loop {
            let found = {
                let inputs = io.brain_inputs.lock().unwrap();
                inputs.iter().skip(offset).find_map(|input| match input {
                    BrainInput::Observation { observation, .. } => Some(observation.observation_id),
                    _ => None,
                })
            };
            if let Some(found) = found {
                return found;
            }
            tokio::task::yield_now().await;
        }
    })
    .await
    .expect("fresh observation timed out")
}

async fn start_prompt(
    control: &ControlHandle,
    io: &Harness,
    text: &str,
) -> tokio::task::JoinHandle<Result<CommandOutcome, deskdive::control::ControlError>> {
    let handle = control.clone();
    let text = text.to_owned();
    let terminal = tokio::spawn(async move {
        handle
            .command_with_origin(CommandOrigin::LocalText, text)
            .await
    });
    until_inputs(io, 2).await;
    terminal
}

#[tokio::test]
async fn portable_full_loop_records_one_typed_action_and_finishes_completed() {
    let fixture: Value = serde_json::from_str(FULL_LOOP).unwrap();
    let fake = Arc::new(FakeDesktop::new());
    let io = Arc::new(Harness::default());
    let control = control_with(fake.clone(), &io).await;

    let terminal = start_prompt(&control, &io, fixture["final_text"].as_str().unwrap()).await;
    let first = control.status().await.unwrap();
    assert_eq!(first.state, SessionState::Running);
    let inputs = io.brain_inputs.lock().unwrap().clone();
    assert!(matches!(&inputs[0], BrainInput::Text(text)
        if text == fixture["final_text"].as_str().unwrap()));
    let BrainInput::Observation { observation, scene_revision } = &inputs[1] else {
        panic!("first observation missing")
    };
    let bounds = &fixture["first_observation"]["expected_bounds"];
    let expected_origin = (
        bounds[0].as_f64().unwrap() as i32,
        bounds[1].as_f64().unwrap() as i32,
    );
    let expected_size = (
        fixture["first_observation"]["minimum_width"].as_u64().unwrap() as u32,
        fixture["first_observation"]["minimum_height"].as_u64().unwrap() as u32,
    );
    assert_eq!((observation.bounds.x, observation.bounds.y), expected_origin);
    assert_eq!((observation.bounds.width, observation.bounds.height), expected_size);
    assert_eq!(first.observation_id, Some(observation.observation_id));
    assert!(*scene_revision <= first.scene_revision);

    let point = point(&fixture["proposal"]["point"]);
    let offset = io.brain_inputs.lock().unwrap().len();
    let command = send_update(&io, &first, None, click(point)).await;
    let (result_id, result) = next_tool_result(&io, offset).await;
    assert_eq!(result_id, command.command_id);
    assert!(matches!(result, ResultMsg::Verified(_) | ResultMsg::Executed { .. }), "{result:?}");
    let fresh = next_observation_id(&io, offset).await;
    assert!(fresh > observation.observation_id);
    assert_eq!(
        fake.recorded(),
        [Primitive::Click { point, button: MouseButton::Left, count: 1 }]
    );

    // Next model decision: finish after receiving the fresh observation and tool result.
    let status = control.status().await.unwrap();
    assert_eq!(status.state, SessionState::Running);
    sender(&io).unbounded_send(BrainEvent::Finished).unwrap();
    let outcome = timeout(Duration::from_secs(2), terminal)
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    assert_eq!(outcome, CommandOutcome::Completed);
    assert_eq!(fake.recorded().len(), 1);
}

#[tokio::test]
async fn invalid_coordinates_are_refused_and_boundary_click_is_a_valid_near_miss() {
    let fixture = failures();
    let invalid = &fixture["invalid_coordinates"];
    let fake = Arc::new(FakeDesktop::new());
    let io = Arc::new(Harness::default());
    let control = control_with(fake.clone(), &io).await;
    let _terminal = start_prompt(&control, &io, "validate coordinates").await;
    let mut status = control.status().await.unwrap();

    for raw in invalid["invalid_points"].as_array().unwrap() {
        let offset = io.brain_inputs.lock().unwrap().len();
        send_update(&io, &status, None, click(point(raw))).await;
        let (_, result) = next_tool_result(&io, offset).await;
        let ResultMsg::Failed(reason) = result else {
            panic!("expected invalid coordinates refusal, got {result:?}")
        };
        assert!(reason.contains(invalid["expected_error_fragment"].as_str().unwrap()), "{reason}");
        assert!(fake.recorded().is_empty(), "invalid point {raw} reached the desktop");
        status = control.status().await.unwrap();
    }

    for raw in invalid["near_miss_points"].as_array().unwrap() {
        let offset = io.brain_inputs.lock().unwrap().len();
        let p = point(raw);
        send_update(&io, &status, None, click(p)).await;
        let (_, result) = next_tool_result(&io, offset).await;
        assert!(matches!(result, ResultMsg::Verified(_) | ResultMsg::Executed { .. }), "{result:?}");
        status = control.status().await.unwrap();
    }
    let recorded = fake.recorded();
    assert_eq!(recorded.len(), 2);
    assert!(matches!(recorded[0], Primitive::Click { point: p, .. } if p.x == 0.0 && p.y == 0.0));
    assert!(matches!(recorded[1], Primitive::Click { point: p, .. } if p.x == 1.0 && p.y == 1.0));
}

#[tokio::test]
async fn stale_observation_is_nacked_and_unchanged_token_remains_valid() {
    let fixture = failures();
    let fake = Arc::new(FakeDesktop::new());
    let io = Arc::new(Harness::default());
    let control = control_with(fake.clone(), &io).await;
    let _terminal = start_prompt(&control, &io, "inspect a subject").await;
    let first = control.status().await.unwrap();
    let old_envelope = envelope(&first);
    // A successful call produces a fresh observation and retires the old token.
    let offset = io.brain_inputs.lock().unwrap().len();
    let mut first_call = old_envelope.clone();
    first_call.command_id = "first-call".into();
    sender(&io)
        .unbounded_send(BrainEvent::Update {
            envelope: first_call,
            update: click(NormPoint { x: 0.2, y: 0.2 }),
        })
        .unwrap();
    let (_, result) = next_tool_result(&io, offset).await;
    assert!(matches!(result, ResultMsg::Verified(_) | ResultMsg::Executed { .. }), "{result:?}");
    let fresh_id = next_observation_id(&io, offset).await;
    assert_ne!(Some(fresh_id), first.observation_id);
    assert_eq!(fake.recorded().len(), 1);

    let offset = io.brain_inputs.lock().unwrap().len();
    let mut stale = old_envelope;
    stale.command_id = "stale-call".into();
    sender(&io)
        .unbounded_send(BrainEvent::Update {
            envelope: stale,
            update: click(NormPoint { x: 0.25, y: 0.5 }),
        })
        .unwrap();
    let (id, result) = next_tool_result(&io, offset).await;
    assert_eq!(id, "stale-call");
    assert!(
        matches!(result, ResultMsg::Nack { ref reason, .. }
            if reason == fixture["stale_observation"]["expected_reason"].as_str().unwrap()),
        "{result:?}"
    );
    assert_eq!(fake.recorded().len(), 1, "stale token must not act");
    assert!(matches!(fake.recorded()[0], Primitive::Click { point: p, .. } if p.x == 0.2));

    // Near miss: the current token stays valid while no new capture intervenes.
    let current = control.status().await.unwrap();
    let wait = Update::Ready(Action::Wait(Duration::from_millis(
        fixture["stale_observation"]["near_miss_wait_ms"].as_u64().unwrap(),
    )));
    let offset = io.brain_inputs.lock().unwrap().len();
    let mut same = envelope(&current);
    same.command_id = "same-token".into();
    sender(&io)
        .unbounded_send(BrainEvent::Update { envelope: same, update: wait })
        .unwrap();
    let (id, result) = next_tool_result(&io, offset).await;
    assert_eq!(id, "same-token");
    assert!(matches!(result, ResultMsg::Executed { .. }), "{result:?}");
}

#[tokio::test]
async fn duplicate_call_id_is_refused_by_gemini_http_and_two_distinct_calls_work() {
    let fixture = failures();
    let case = &fixture["duplicate_proposal"];
    let duplicate = case["duplicate_id"].as_str().unwrap();
    let p = point(&case["point"]);

    // Same call id twice in one Gemini HTTP response is a protocol error, no Update emitted.
    let (address, server) = loopback_gemini(json!({
        "candidates":[{"content":{"role":"model","parts":[
            {"functionCall":{"id":duplicate,"name":"click","args":{"target":{"point":{"x":p.x,"y":p.y}}}}},
            {"functionCall":{"id":duplicate,"name":"click","args":{"target":{"point":{"x":p.x,"y":p.y}}}}}
        ]},"finishReason":"STOP"}],
        "usageMetadata":{"promptTokenCount":1,"candidatesTokenCount":1}
    })).await;
    let brain = gemini_brain(address, "gemini-custom");
    let outcome = brain
        .open(gemini_ctx("duplicate"), iter([BrainInput::Text("click".into())]).boxed())
        .try_collect::<Vec<_>>()
        .await;
    server.await.unwrap();
    assert!(matches!(outcome, Err(ModelError::Protocol(_))), "{outcome:?}");

    // Near miss: two calls with the same arguments but distinct ids both come through.
    let ids = case["near_ids"].as_array().unwrap();
    let (address, server) = loopback_gemini(json!({
        "candidates":[{"content":{"role":"model","parts":[
            {"functionCall":{"id":ids[0],"name":"click","args":{"target":{"point":{"x":p.x,"y":p.y}}}}},
            {"functionCall":{"id":ids[1],"name":"click","args":{"target":{"point":{"x":p.x,"y":p.y}}}}}
        ]},"finishReason":"STOP"}],
        "usageMetadata":{"promptTokenCount":2,"candidatesTokenCount":2}
    })).await;
    let brain = gemini_brain(address, "gemini-custom");
    let events = brain
        .open(gemini_ctx("distinct"), iter([BrainInput::Text("click".into())]).boxed())
        .try_collect::<Vec<_>>()
        .await
        .unwrap();
    server.await.unwrap();
    let updates: Vec<_> = events
        .iter()
        .filter_map(|e| match e {
            BrainEvent::Update { envelope, update } => Some((envelope.command_id.clone(), update.clone())),
            _ => None,
        })
        .collect();
    assert_eq!(updates.len(), 2, "{events:?}");
    assert_eq!(updates[0].0, ids[0].as_str().unwrap());
    assert_eq!(updates[1].0, ids[1].as_str().unwrap());
    assert_eq!(updates[0].1, updates[1].1);

    // Owner repeat guard still allows two separate calls with identical arguments.
    let fake = Arc::new(FakeDesktop::new());
    let io = Arc::new(Harness::default());
    let control = control_with(fake.clone(), &io).await;
    let _terminal = start_prompt(&control, &io, "two calls").await;
    for id in ids {
        let status = control.status().await.unwrap();
        let offset = io.brain_inputs.lock().unwrap().len();
        send_update(&io, &status, Some(id.as_str().unwrap()), click(p)).await;
        let (_, result) = next_tool_result(&io, offset).await;
        assert!(matches!(result, ResultMsg::Verified(_) | ResultMsg::Executed { .. }), "{result:?}");
    }
    assert_eq!(fake.recorded().len(), 2);
}

struct FlakyDesktop {
    inner: Arc<FakeDesktop>,
    fail_next: AtomicBool,
}

impl DesktopBackend for FlakyDesktop {
    fn observe(&self, request: CaptureRequest) -> BoxFuture<'_, Result<Observation, DesktopError>> {
        self.inner.observe(request)
    }
    fn apply(
        &self,
        id: u64,
        primitive: Primitive,
        token: CancellationToken,
    ) -> BoxFuture<'_, Result<Receipt, DesktopError>> {
        let fail = self.fail_next.swap(false, Ordering::SeqCst);
        let inner = self.inner.clone();
        Box::pin(async move {
            if fail {
                Err(DesktopError::Backend("fixture apply failure".into()))
            } else {
                inner.apply(id, primitive, token).await
            }
        })
    }
    fn events(&self) -> BoxStream<'static, Result<deskdive::desktop::InputEvent, DesktopError>> {
        self.inner.events()
    }
    fn release_all_inputs(&self) -> BoxFuture<'_, Result<(), DesktopError>> {
        self.inner.release_all_inputs()
    }
    fn capabilities(&self) -> deskdive::desktop::Capabilities {
        self.inner.capabilities()
    }
}

#[tokio::test]
async fn failed_effect_is_reported_without_retry_and_next_fresh_action_succeeds() {
    let fixture = failures();
    let p = point(&fixture["failed_effect"]["point"]);
    let fake = Arc::new(FakeDesktop::new());
    let desktop = Arc::new(FlakyDesktop {
        inner: fake.clone(),
        fail_next: AtomicBool::new(true),
    });
    let io = Arc::new(Harness::default());
    let control = control_with(desktop, &io).await;
    let _terminal = start_prompt(&control, &io, "apply once").await;
    let status = control.status().await.unwrap();

    let offset = io.brain_inputs.lock().unwrap().len();
    send_update(&io, &status, Some("failed-call"), click(p)).await;
    let (id, result) = next_tool_result(&io, offset).await;
    assert_eq!(id, "failed-call");
    let ResultMsg::Failed(reason) = result else {
        panic!("expected failed effect, got {result:?}")
    };
    assert!(reason.contains(fixture["failed_effect"]["error"].as_str().unwrap()), "{reason}");
    assert!(fake.recorded().is_empty(), "failed effect must not auto-retry");

    // Near miss: a fresh successful call on the same desktop records exactly one primitive.
    let fresh_status = control.status().await.unwrap();
    let offset = io.brain_inputs.lock().unwrap().len();
    send_update(&io, &fresh_status, Some("fresh-call"), click(p)).await;
    let (id, result) = next_tool_result(&io, offset).await;
    assert_eq!(id, "fresh-call");
    assert!(matches!(result, ResultMsg::Verified(_) | ResultMsg::Executed { .. }), "{result:?}");
    assert_eq!(fake.recorded().len(), 1);
}

#[tokio::test(start_paused = true)]
async fn stop_during_delayed_brain_reply_records_no_action_and_invalidates_generation() {
    let fixture = failures();
    let p = point(&fixture["slow_reply"]["point"]);
    let delay = Duration::from_secs(fixture["slow_reply"]["delay_seconds"].as_u64().unwrap());
    let fake = Arc::new(FakeDesktop::new());
    let io = Arc::new(Harness::default());
    let control = control_with(fake.clone(), &io).await;
    let terminal = start_prompt(&control, &io, "wait for my slow reply").await;
    let first = control.status().await.unwrap();
    let old = envelope(&first);
    let delayed = sender(&io);
    let delayed_task = tokio::spawn(async move {
        sleep(delay).await;
        let _ = delayed.unbounded_send(BrainEvent::Update {
            envelope: old,
            update: click(p),
        });
    });
    control.stop().await.unwrap();
    let stopped = control.status().await.unwrap();
    assert_eq!(stopped.state, SessionState::Terminated);
    assert!(stopped.generation_id > first.generation_id);
    assert_eq!(
        timeout(Duration::from_secs(2), terminal).await.unwrap().unwrap().unwrap(),
        CommandOutcome::Stopped
    );
    delayed_task.await.unwrap();
    tokio::time::advance(delay + Duration::from_millis(1)).await;
    tokio::task::yield_now().await;
    assert!(fake.recorded().is_empty(), "late reply after Stop must not act");
    assert_eq!(control.status().await.unwrap().generation_id, stopped.generation_id);
}

#[tokio::test]
async fn delayed_reply_without_stop_still_completes_normally() {
    let fixture = failures();
    let p = point(&fixture["slow_reply"]["point"]);
    let delay = Duration::from_secs(fixture["slow_reply"]["near_miss_delay_seconds"].as_u64().unwrap());
    let fake = Arc::new(FakeDesktop::new());
    let io = Arc::new(Harness::default());
    let control = control_with(fake.clone(), &io).await;
    let terminal = start_prompt(&control, &io, "slow but no stop").await;
    let first = control.status().await.unwrap();
    let delayed = sender(&io);
    tokio::spawn(async move {
        sleep(delay).await;
        let _ = delayed.unbounded_send(BrainEvent::Update {
            envelope: envelope(&first),
            update: click(p),
        });
    });
    let (_, result) = next_tool_result(&io, 2).await;
    assert!(matches!(result, ResultMsg::Verified(_) | ResultMsg::Executed { .. }), "{result:?}");
    assert_eq!(fake.recorded().len(), 1);
    sender(&io).unbounded_send(BrainEvent::Finished).unwrap();
    let outcome = timeout(Duration::from_secs(2), terminal).await.unwrap().unwrap().unwrap();
    assert_eq!(outcome, CommandOutcome::Completed);
}

#[tokio::test]
async fn missing_usage_does_not_fabricate_zero_priced_tokens_and_present_usage_counts_exactly() {
    let fixture = failures();
    let case = &fixture["missing_usage"];
    let text = case["reply_text"].as_str().unwrap();
    let model_id = case["model"].as_str().unwrap();
    let missing = json!({
        "candidates":[{"content":{"role":"model","parts":[{"text":text}]},"finishReason":"STOP"}]
    });
    let (address, server) = loopback_gemini(missing).await;
    let brain = gemini_brain(address, model_id);
    let events = brain
        .open(gemini_ctx("missing-usage"), iter([BrainInput::Text("go".into())]).boxed())
        .try_collect::<Vec<_>>()
        .await
        .unwrap();
    server.await.unwrap();
    assert!(matches!(events.last(), Some(BrainEvent::Finished)));
    let usage = brain.usage();
    assert_eq!(
        (usage.input_tokens, usage.output_tokens),
        (case["expected_tokens"]["input"].as_u64().unwrap(),
         case["expected_tokens"]["output"].as_u64().unwrap())
    );
    // Pinned DeskDive has no explicit missing-usage flag. With an unknown model
    // price, a zero-usage record is quoted as Unknown rather than a known $0.
    let record = UsageRecord::from_brain_usage(0, "brain", "gemini", model_id, usage, 0, 0);
    assert_eq!(record.micro_usd, None);
    assert_eq!(format_cost(0, true), "Unknown");

    let reported = &case["near_miss_usage"];
    let present = json!({
        "candidates":[{"content":{"role":"model","parts":[{"text":text}]},"finishReason":"STOP"}],
        "usageMetadata":{
            "promptTokenCount": reported["promptTokenCount"],
            "candidatesTokenCount": reported["candidatesTokenCount"]
        }
    });
    let (address, server) = loopback_gemini(present).await;
    let brain = gemini_brain(address, model_id);
    let events = brain
        .open(gemini_ctx("present-usage"), iter([BrainInput::Text("go".into())]).boxed())
        .try_collect::<Vec<_>>()
        .await
        .unwrap();
    server.await.unwrap();
    assert!(matches!(events.last(), Some(BrainEvent::Finished)));
    let usage = brain.usage();
    assert_eq!(
        (usage.input_tokens, usage.output_tokens),
        (reported["expected_input"].as_u64().unwrap(),
         reported["expected_output"].as_u64().unwrap())
    );
}

fn gemini_ctx(session: &str) -> Ctx {
    Ctx {
        budget: None,
        execution_mode: Default::default(),
        command_origin: None,
        memory: Default::default(),
        session_id: session.into(),
        generation_id: 1,
        deadline: Instant::now() + Duration::from_secs(5),
        cancellation_token: Default::default(),
    }
}

fn gemini_brain(address: SocketAddr, model: &str) -> Arc<dyn deskdive::models::Brain> {
    let profile = ProfileConfig {
        adapter: "gemini-http".into(),
        model: Some(model.into()),
        api_key_env: None,
        endpoint: Some(format!("http://{address}/v1beta")),
        thinking: None,
        reasoning_effort: None,
        cache: None,
        timeout_secs: None,
        vision_max_edge: None,
    };
    brain::build(&profile, Some("fixture-key")).unwrap()
}

async fn loopback_gemini(response: Value) -> (SocketAddr, tokio::task::JoinHandle<()>) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let server = tokio::spawn(async move {
        let (socket, _) = listener.accept().await.unwrap();
        let mut reader = BufReader::new(socket);
        let mut head = String::new();
        loop {
            let mut line = String::new();
            assert_ne!(reader.read_line(&mut line).await.unwrap(), 0);
            head.push_str(&line);
            if line == "\r\n" { break; }
        }
        let length = head
            .lines()
            .find_map(|line| {
                let lower = line.to_ascii_lowercase();
                lower.strip_prefix("content-length:").map(|v| v.trim().parse::<usize>().unwrap())
            })
            .unwrap_or(0);
        let mut body = vec![0; length];
        reader.read_exact(&mut body).await.unwrap();
        let data = response.to_string();
        let headers = format!(
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
            data.len()
        );
        let socket = reader.into_inner();
        let mut socket = socket;
        socket.write_all(headers.as_bytes()).await.unwrap();
        socket.write_all(data.as_bytes()).await.unwrap();
        socket.shutdown().await.unwrap();
    });
    (address, server)
}
