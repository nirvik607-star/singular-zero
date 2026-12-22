# Windows 11 · reviewed Gemini trial

1. Create a Python 3.12 virtual environment in the repository root with
   `py -3.12 -m venv .venv`. Install the Windows dependencies with
   `.venv\Scripts\python.exe -m pip install -r windows\requirements.txt`.
2. Get [Oriel v0.1.3](https://github.com/YordiLorenzo/oriel/releases/tag/v0.1.3).
   Put oriel.exe and SHA256SUMS in the ignored .runtime directory in the repository root.
   Verify the GitHub attestation with `gh attestation verify .runtime/oriel.exe -R YordiLorenzo/oriel`.
   The driver enforces the pinned executable digest in adapter/wire.py. Do not disable Windows protections.
3. Open `windows\Zero.cmd`. An existing Python environment may be selected via ZERO_VENV
   and an absolute executable path via ZERO_ORIEL. Use `--v2 --doctor` for diagnostics or
   `--legacy` for the earlier bar. Keep other desktop controllers stopped.
4. List windows locally. Pick one disposable, non-private window. Enter a goal or
   use Speak once if the local voice assets are present. Inspect locally, read
   the exact goal and rows, then decide whether to send them to Google. The
   system instruction is in [trial.py](trial.py). Labels can contain private text.
   No automatic microphone, provider validation, screenshots or session key storage.
5. Check the proposed target and action. Allow one step or cancel. Stay still during
   execution. Esc inside Zero cancels pending work. Mouse or key activity can invalidate
   an action. An in-flight effect or network request cannot be withdrawn. Check
   the target directly after any uncertain result. Never use sensitive or production data.

The initial model is Gemini 3.5 Flash-Lite. One alternate model can be selected
manually. Estimated session budget is $0.50 with 20% reserved for uncertainty.
Closing restarts the ledger. The actual bill depends on the provider. Diagnostics
retain at most 96 categorical and numeric events under .runtime/latest.jsonl.
A user must authorize every call. No background inference runs.

Speech reuses the preview recognizer. Set ZERO_VOICE_VENV to a compatible
sherpa-onnx, NumPy and sounddevice environment, ZERO_ASR_DIR to the local
Parakeet directory and ZERO_VAD_FILE to Silero. See [model provenance](../assets/voice-manifest.json).
Typed requests work without the voice environment.

Read [the integration notes](../docs/INTEGRATION.md) before extending the driver.

## Frozen G0 reference: Windows preview 1221.6

`windows/preview_1221_6/` is the frozen 1221.6 development reference. It includes a top bar, local speech worker, a limited interpreter, guarded Windows operations, and offscreen tests. It cannot yet handle arbitrary desktop requests. The shared comparison has no input authority. The public launch starts muted. Run only one copy and keep real work away from testing.

### Prepare an isolated checkout

Use 64-bit Windows and Python 3.12. From the repository root in PowerShell, after reviewing dependencies, run the following. The first two commands create a project environment and install the preview dependencies. The test suite uses an offscreen Qt surface and local test doubles, including a loopback HTTP fixture.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r windows\requirements.txt
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -B -m unittest discover -s windows\preview_1221_6
Remove-Item Env:QT_QPA_PLATFORM
```

The shared comparison needs no Windows packages. Run it separately as described in the root README. For the actual bar, use a normal PowerShell session with the offscreen setting unset. Start muted via `windows\Zero.cmd`. The host can also use an absolute `ZERO_VENV` path and a separate absolute `ZERO_VOICE_VENV` for speech. The worker loads only the chosen environment's site-packages and `windows\preview_1221_6`.

### Voice prerequisites

Install `windows\requirements-voice.txt` with the same environment's pip. Provide compatible, legally obtained Parakeet TDT v3 INT8 sherpa-onnx transducer and Silero ONNX assets. No model is downloaded automatically. See [`assets/voice-manifest.json`](../assets/voice-manifest.json) for pinned upstream repos, licenses, and SHA-256 verification fields. Place the files as follows at the repository root:

```text
.local/int8/encoder.int8.onnx
.local/int8/decoder.int8.onnx
.local/int8/joiner.int8.onnx
.local/int8/tokens.txt
.local/silero_vad_v6.2.3.onnx
```

Run `.\.venv\Scripts\python.exe -B windows\preview_1221_6\doctor.py` to check legacy preview dependencies. It is deprecated in favor of `windows\adapter\doctor_v2.py` (`python -B -m zero_core.app --doctor`). Comet browser and the optional local classifier are reported as **optional** so missing Comet does not fail the check. To enable the optional local classifier in the frozen preview, set `ZERO_LOCAL_MODEL` to the local GGUF file path; no personal home-directory path is hardcoded. An environment check cannot certify a mic or a desktop effect.

Only the device owner should tap the microphone in an isolated environment. Speech can trigger effects without a wake word. Use the visible mic control to stop, close the bar after testing and never test on a real draft. Avoid the optional trace on private work. See [security](../SECURITY.md).

The preview blocks a search if the entire confirmation would be wider than 344 pixels. This can reject even short words at some display scales. Keep the full destination and query legible in any replacement.

### Porting from Mac

Keep OS-specific reference lookup and action validation in this directory. Translate UI Automation to the same synthetic scene contract as the Mac adapter. Preserve takeover, foreground checks and independent readback. Reproduce a stale response after a focus change, including a focus change that later reverts. No second active listener or desktop executor.
