# Windows

This directory hosts two distinct paths:

1. **Stage 0 Windows 11 path (`windows/adapter/` — active target):** Gemini + `oriel v0.1.3` (Apache-2.0) adapter connected to `zero_core`.
2. **Frozen G0 1221.6 preview (`windows/preview_1221_6/` — reference baseline):** Legacy top bar, local speech worker, guarded UI Automation executor, and offscreen test suite preserved as the G0 reference.

## Stage 0: Windows 11 Gemini + `oriel v0.1.3`

Run the Stage 0 doctor and app from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -B -m zero_core.app --doctor
.\.venv\Scripts\python.exe -B -m zero_core.app
```

You can also invoke the v2 launcher via `windows\Zero.cmd --v2` (passes additional flags through to `zero_core.app`). The Stage 0 Windows adapter diagnostics live in `windows\adapter\doctor_v2.py`.

For pinned voice model provenance and license boundaries, see [`assets/voice-manifest.json`](../assets/voice-manifest.json). Never bundle `espeak-ng` / `libespeak-ng` (GPL-3.0-or-later) into the installer; use permissive G2P or an optional user-installed CLI.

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
