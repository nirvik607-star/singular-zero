# Third-party source and licenses

Singular Zero's original code is licensed under [Apache License 2.0](LICENSE). Third-party files and dependencies retain their respective licenses.

## Quarantined Windows preview (`windows/preview_1221_6/`)

[opendive.js](windows/preview_1221_6/upstream/opendive.js) (moved from `windows/upstream/opendive.js` during preview quarantine) contains excerpts from [app/commands.js](https://github.com/elreco/opendive/blob/88031e7778b4a925b5692fa706697ca717a6b8ed/app/commands.js), [app/conversation.js](https://github.com/elreco/opendive/blob/88031e7778b4a925b5692fa706697ca717a6b8ed/app/conversation.js) and [app/bar-bounds.js](https://github.com/elreco/opendive/blob/88031e7778b4a925b5692fa706697ca717a6b8ed/app/bar-bounds.js) at v1.11.2. Copyright 2026 Saad Kamal and Opensky contributors. [MIT notice](windows/preview_1221_6/upstream/OpenDive-LICENSE.txt). Exports and dependencies were removed, the wake prefix changed, newer JS syntax and trimEnd adapted for Qt, and `placeZero` and `followUp` added. `requests_local.py` evaluates the local file in `QJSEngine` and passes primitive arguments for prefix removal, punctuation, follow-up detection and work-area placement. No IPC, credentials, shell, driver or Qt objects are exposed to this script.

Internal provenance notes (pending owner archival record):
- [windows/preview_1221_6/layout.py](windows/preview_1221_6/layout.py): header records adaptation from Singular `window_ops.py` (license/archival provenance notice pending owner record).
- [windows/preview_1221_6/target.py:475](windows/preview_1221_6/target.py#L475): `focus_comet_root` records adaptation from V1 `controls.focus_window` (license/archival provenance notice pending owner record).

## Bundled isolated Python extracts (`zero_core/upstream/`)

The portable comparison uses these adapted, isolated Python extracts. Each file identifies its changes.

The [Jump Master loop](zero_core/upstream/jump_loop.py) extracts [Freefall outer stepping and checks](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/src/freefall/brain/loop.py) under [MIT](zero_core/upstream/LICENSE-jump-master). The [LocalDive loop](zero_core/upstream/localdive_loop.py) extracts [AgentLoop.run and validation](https://github.com/harvestingmoon/localdive/blob/d87c8bd661049e81086d6fbfc3aeab831435d74d/src/localdive/agent/loop.py) under [Apache 2.0](zero_core/upstream/LICENSE-localdive). Desktop imports and service dependencies were removed and replaced with isolated comparison interfaces.

| Source and revision | Extract | License |
| --- | --- | --- |
| [Freefall](https://github.com/fetw882/freefall/tree/9f5b93e08939096f24f5ef9637358421c5c2d7fe/src/freefall) | [commands and element tables](zero_core/upstream/freefall_table.py) | [MIT](zero_core/upstream/LICENSE-freefall) |
| [Jump Master](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/src/freefall/brain/prompt.py) | [text context](zero_core/upstream/jump_context.py) | [MIT](zero_core/upstream/LICENSE-jump-master) |
| [LocalDive fork](https://github.com/harvestingmoon/localdive/tree/d87c8bd661049e81086d6fbfc3aeab831435d74d/src/localdive/agent) | [prompt and JSON call helpers](zero_core/upstream/localdive_calls.py) | [Apache 2.0](zero_core/upstream/LICENSE-localdive) |

## DeskDive integration pin (not vendored; proposed)

[`lymvista/DeskDive`](https://github.com/lymvista/DeskDive/tree/49f84c1a414c021e6101989fbe41bdb88480428e)
is fetched into ignored `.runtime/deskdive` by `integration/deskdive/fetch.py`
at commit `49f84c1a414c021e6101989fbe41bdb88480428e` (v0.4.2 / upstream PR #247),
licensed **MIT OR Apache-2.0**. Its upstream `LICENSE-MIT`, `LICENSE-APACHE`,
`NOTICE` and `THIRD_PARTY_LICENSES` stay with that fetched checkout; no DeskDive
source is copied into tracked Zero files. The pin-plus-fetch approach is
proposed pending maintainer agreement. See `integration/deskdive/README.md`
and `BUILD-macOS.md`.

## Planned & pinned upstream dependencies (not yet vendored; 2026-12-22 audit)

Dependencies are installed separately under their own terms. Full audit details live in [docs/RESEARCH-2026-12-22.md](docs/RESEARCH-2026-12-22.md).

| Dependency | Pinned revision / release | License `[VERIFIED_LIVE]` | Notes & constraints |
| --- | --- | --- | --- |
| [`YordiLorenzo/oriel`](https://github.com/YordiLorenzo/oriel) | `v0.1.3` (`d2f3962a05f8db0299417bb115dea4e94cf28450`) | Apache-2.0 | Minimum `v0.1.3` required (fixes `.bat`/`.cmd`/shortcut launch bypass). Verify `SHA256SUMS` + `gh attestation verify`. |
| [`vercel-labs/agent-desktop`](https://github.com/vercel-labs/agent-desktop) | `821a25e67d49bfb8824e643903a27dde4c418dae` | Apache-2.0 | Echo-paced typing readback + `details.typing` (`76cee7d`). |
| [`microsoft/Hybrid-Computer-Use`](https://github.com/microsoft/Hybrid-Computer-Use) | HEAD `3dce91a97018837ea4bf5522924e6851ec2cb4a0` | MIT (plus MIT/Apache-2.0 `THIRD_PARTY_NOTICES.md`) | Window-layout lease & ROI crop provider. |
| [`microsoft/playwright`](https://github.com/microsoft/playwright) & [`browserbase/stagehand`](https://github.com/browserbase/stagehand) | Pin SHA prior to import | Apache-2.0 (Playwright), MIT (Stagehand) | Stagehand `localBrowser` mode only; never `stagehand-python` or `BROWSERBASE_API_KEY`. |
| [`Samad126/veilrig`](https://github.com/Samad126/veilrig) | Pin SHA prior to import | MIT | Reference for interruptible waits & image-history pruning. |
| [`snakers4/silero-vad`](https://github.com/snakers4/silero-vad) | Pin release prior to bundling | MIT | Local voice activity detection. |
| [`pipecat-ai/smart-turn`](https://github.com/pipecat-ai/smart-turn) v3 | Pin release prior to bundling | BSD-2-Clause | Local semantic end-of-turn detection. |
| [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) | Pin model card/export prior to bundling | CC-BY-4.0 | Retain attribution notice; review chosen export license before redistribution. |
| Kokoro-82M + `kokoro-onnx` + [`hexgrad/misaki`](https://github.com/hexgrad/misaki) | Pin release prior to bundling | Apache-2.0 (Kokoro-82M, `misaki`), MIT (`kokoro-onnx`) | Use permissive G2P / external optional CLI / OS TTS fallback only (see exclusions below). |
| WebRTC AEC3 | Pin release prior to bundling | BSD-3-Clause | Acoustic echo cancellation for barge-in. |

### Explicitly excluded licenses & paths (DO NOT BUNDLE)

- **`espeak-ng` / `libespeak-ng` (GPL-3.0-or-later):** Unconditionally pulled by `pip install kokoro` (`hexgrad/kokoro#247`) `[VERIFIED_LIVE]`. Excluded from all Singular Zero bundles and default installs.
- **`trycua/cua` `Spaces` & `libs/cua-driver-bench` (FSL-1.1-MIT):** Non-permissive carve-out inside an otherwise MIT repo `[VERIFIED_LIVE]`. Strictly quarantined and excluded.
- **`ChenlizheMe/deepseek-open-skydive` (`null` license):** Concept reference only; zero copied code.
- **Rejected non-permissive TTS/tools:** `XTTS-v2` (non-commercial), `Leokani-tts` (`$1M` cap), `linger` (core license `"Other"`).

No vendor binaries, hosted credentials, product artwork or model files are included. The reviewed fork list in [source notes](docs/SOURCE-REVIEW.md) does not imply incorporation or endorsement.
