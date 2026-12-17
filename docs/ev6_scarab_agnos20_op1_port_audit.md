# EV6 / CarrotPilot: openpilot 1.0, Scarab, and AGNOS 20 port audit

Date: 2026-12-17
Target base: `bin9208/carrot-rust-dev`
Working branch: `work/ev6-scarab-agnos20-op1`
Base commit: `234468f26e44dfff164b49b88ff615f9fde618f1`

## Scope and safety boundary

This is an integration audit, not a claim that a new model or OS is ready for the vehicle. Do not flash AGNOS, replace model weights, change the active C4 branch, or enable new longitudinal behavior based on this document. Preserve the existing CarrotPilot vehicle/safety policy and EV6 changes while porting upstream pieces in isolated stages.

## Verified baseline in this branch

- `openpilot/common/version.h`: `COMMA_VERSION "0.11.1"`.
- `openpilot/system/hardware/tici/agnos.json` and `agnos-tici.json`: custom AGNOS 19.8 Carrot Bluetooth build manifests; the C4/C3X manifest points at the `agnos-19.8-carrot-bt1` boot/system images.
- `openpilot/selfdrive/modeld/model_catalog/catalog.json`: Carrot's external model catalog includes N16 Nav, MD v3, Flip Flop, Light speed, and Light speed 2. There is no Scarab entry in the repository tree.
- `openpilot/selfdrive/modeld/model_catalog/n16.json`: N16 has a legacy generic model contract with `new_img=(2,6,128,256)`, navigation inputs, recurrent queues, and an output vector of 18,580 values.
- `openpilot/selfdrive/carrot/traffic_stop.py`: Carrot has its own signal-stop obstacle shaping and stationary model-lead matcher. This is not the upstream 1.0 smart-lead planner.
- The current Rust branch has JetLink / external GPU runtime integration. The latest base commit message concerns Jetson model catalog and diagnostics; that work must remain intact.

## Official openpilot 1.0 findings

Primary sources:
- https://blog.comma.ai/1.0release/
- https://blog.comma.ai/1.0release-model-card/
- https://github.com/commaai/openpilot

The official release notes dated 2026-12-15 describe:
- openpilot version 1.0 and autospeed as the default end-to-end longitudinal policy;
- Scarab as the distilled on-device model (27.9M pre-training parameters; FastViT-T12 encoder), while Springbok is the large Chestnut model;
- the smart lead planner fusing model predictions (including visual cues such as brake lights and traffic lights) with radar;
- AGNOS 20 for comma four and comma 3X, with a 2.1 GB system image versus 4.7 GB and an advertised 3x boot improvement;
- expanded panda runtime self-checks and duplicated safety decisions.

The model card specifies two 512x256 YUV frames from each road view (narrow and wide), a temporal policy attending to the previous two seconds, and outputs including a 10-second plan, lane/road-edge predictions, lead probability and future lead state, lateral/longitudinal action, and hard-brake probabilities. The release notes explicitly say visual cues are fused with radar in the lead planner; this is not merely a UI feature or a separate traffic-light detector toggle.

## Compatibility assessment

### Scarab: not a drop-in replacement

The current branch's N16/Light-Speed model pipeline and Scarab are materially different contracts. The repository currently has no Scarab model catalog entry, artifact manifest, model parser contract, or explicit Scarab runtime selection. The official model card's encoder, temporal policy, input dimensions, output semantics, and action head differ from the legacy N16 generic artifact interface.

Required port work:
1. Pin the exact official 1.0 source commit and Scarab artifact metadata (hash, size, runtime/backend, license/redistribution terms).
2. Port the official Scarab inference path and preprocessing for C4's Qualcomm GPU, including memory/runtime requirements and recurrent temporal state.
3. Port output decoding and map the new policy/action and lead predictions into Carrot's existing message and planner interfaces.
4. Add strict model contract checks (tensor names, shapes, dtypes, output dimensions, finite values, frame cadence, recurrent-state reset) and fail closed to the existing model if any check fails.
5. Keep the Carrot/EV6 vehicle-control, CAN safety, Panda firmware, and steering behavior unchanged during the first model integration.
6. Run offline replay and regression tests before any parked-device smoke test; no road test is implied by successful loading.

### Brake-light / traffic-light and lead prediction

The official release describes these as visual scene cues learned by the driving model and consumed by a radar/model smart lead planner. Existing Carrot `traffic_stop.py` handles signal-stop distance and queued stationary model-lead matching, but does not prove compatibility with Scarab's lead prediction tensors or reproduce the upstream smart-lead MPC fusion.

Port the upstream lead prediction semantics and planner logic as a separate layer. Preserve Carrot's signal-stop behavior initially; avoid double-counting lead obstacles or replacing the EV6's existing SCC/radar policy without a replay-backed comparison. Add tests for red-to-green release, lead braking, stationary queues, radar dropout, low-confidence model lead, stale frames, and conflicting radar/model trajectories.

### AGNOS 20

The current branch is pinned to a custom AGNOS 19.8 manifest. Official openpilot 1.0's AGNOS 20 is a C4/3X OS transition, not a normal Python package update. The official release describes boot-service consolidation, a reduced system image, and resource isolation. The current Carrot manifest points to custom boot and system images and carries Carrot-specific update/cache/confirmation logic.

Required port work:
1. Identify the exact official AGNOS 20 C4 image/partition manifest and source commit; verify bootloader, kernel, system partition, A/B behavior, and updater assumptions.
2. Diff the official manifest and updater against Carrot's current 19.8 fork, retaining Carrot-specific safeguards and any required hardware patches only where compatible.
3. Check Python, shared libraries, Qualcomm GPU/HTP, camera, Panda, USB, Wi-Fi/Bluetooth, and JetLink runtime compatibility.
4. Rebuild and run updater/manifest tests with mocked partitions and hashes. Never test flashing on the vehicle as part of source integration.
5. Only after image provenance and rollback are established, arrange a controlled parked C4 validation with a recoverable image.

Do not simply copy the upstream `agnos.json` over the custom manifest: the C4 image contains boot/system hashes and A/B/update metadata, and the current fork has a custom updater path.

## Recommended implementation order

1. **Source pin + inventory:** record exact upstream 1.0 commit, Scarab artifact metadata, AGNOS 20 image provenance, and upstream file list.
2. **Pure model adapter:** add Scarab artifact/contract validation and output parser without changing the active model selection.
3. **Offline replay:** compare Scarab output against existing N16/Carrot output on the same logs; validate stop, lead, lane, action and timing semantics.
4. **Smart lead planner:** port model/radar fusion behind an off-by-default experimental gate, with explicit no-stale-data and confidence checks.
5. **AGNOS 20 compatibility branch:** port OS manifest/updater support separately from model changes; verify rollback and cache behavior.
6. **EV6 integration:** retain Hyundai CAN/safety, Carrot steering and longitudinal constraints; run all relevant tests and only then consider parked C4 loading.
7. **Device acceptance:** report source tests, build, parked runtime, and road validation separately. No source-level result should be described as a vehicle safety validation.

## Current result

- Fork confirmed: `kjm0399-boop/openpilot` is a GitHub fork whose parent is `ajouatom/openpilot`.
- The fork contains `bin9208/carrot-rust-dev`.
- Working branch created from that branch: `work/ev6-scarab-agnos20-op1`.
- No driving code, model selection, AGNOS manifest, active branch, or existing branch has been modified in this audit commit.
- Next engineering step is to pin and inspect the official 1.0 source commit and exact Scarab artifact/runtime, then implement the isolated model adapter.
