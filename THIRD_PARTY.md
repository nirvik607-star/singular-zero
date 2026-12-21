# Third-party source and licenses

[upstream/opendive.js](windows/upstream/opendive.js) contains excerpts from [app/commands.js](https://github.com/elreco/opendive/blob/88031e7778b4a925b5692fa706697ca717a6b8ed/app/commands.js), [app/conversation.js](https://github.com/elreco/opendive/blob/88031e7778b4a925b5692fa706697ca717a6b8ed/app/conversation.js) and [app/bar-bounds.js](https://github.com/elreco/opendive/blob/88031e7778b4a925b5692fa706697ca717a6b8ed/app/bar-bounds.js) at v1.11.2. Copyright 2026 Saad Kamal and Opensky contributors. [MIT notice](windows/upstream/OpenDive-LICENSE.txt). Exports and dependencies were removed, the wake prefix changed, newer JS syntax and trimEnd adapted for Qt, and placeZero and followUp added. requests_local.py evaluates the local file in QJSEngine and passes primitive arguments for prefix removal, punctuation, follow-up detection and work-area placement. No IPC, credentials, shell, driver or Qt objects are exposed to this script.

The portable comparison uses these adapted, isolated Python extracts. Each file identifies its changes.

The [Jump Master loop](zero_core/upstream/jump_loop.py) extracts [Freefall outer stepping and checks](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/src/freefall/brain/loop.py) under [MIT](zero_core/upstream/LICENSE-jump-master). The [LocalDive loop](zero_core/upstream/localdive_loop.py) extracts [AgentLoop.run and validation](https://github.com/harvestingmoon/localdive/blob/d87c8bd661049e81086d6fbfc3aeab831435d74d/src/localdive/agent/loop.py) under [Apache 2.0](zero_core/upstream/LICENSE-localdive). Desktop imports and service dependencies were removed and replaced with isolated comparison interfaces.

| Source and revision | Extract | License |
| --- | --- | --- |
| [Freefall](https://github.com/fetw882/freefall/tree/9f5b93e08939096f24f5ef9637358421c5c2d7fe/src/freefall) | [commands and element tables](zero_core/upstream/freefall_table.py) | [MIT](zero_core/upstream/LICENSE-freefall) |
| [Jump Master](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/src/freefall/brain/prompt.py) | [text context](zero_core/upstream/jump_context.py) | [MIT](zero_core/upstream/LICENSE-jump-master) |
| [LocalDive fork](https://github.com/harvestingmoon/localdive/tree/d87c8bd661049e81086d6fbfc3aeab831435d74d/src/localdive/agent) | [prompt and JSON call helpers](zero_core/upstream/localdive_calls.py) | [Apache 2.0](zero_core/upstream/LICENSE-localdive) |

No vendor binaries, hosted credentials, product artwork or model files are included. Dependencies are installed separately under their own terms. Review the licenses of any chosen export of [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) and [Silero VAD](https://github.com/snakers4/silero-vad) before use or redistribution. The reviewed fork list in [source notes](docs/SOURCE-REVIEW.md) does not imply incorporation or endorsement.
