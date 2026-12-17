# EV6 Scarab / openpilot 1.0 full-stack test branch plan (AGNOS upgrade deferred)

Date: 2026-12-17
Target branch: `work/ev6-scarab-agnos20-op1`
Base Carrot branch: `bin9208/carrot-rust-dev`
Target hardware: comma four (C4) standalone, Qualcomm/QCOM
Explicit exclusions: eGPU, Jetson, Chestnut, Springbok, sleep-warning feature.

## Product direction

This branch is an experimental full-stack openpilot 1.0 / Scarab port, not a Carrot planner with a new model checkbox. Scarab is intended to become the primary source of driving decisions. Port the complete on-device 1.0 model contract and the supporting planning path so its scene understanding can influence both lateral and longitudinal behavior.

The original Carrot branches and active vehicle installation must remain untouched. The test branch must be opt-in and must fail closed to the existing safe Carrot behavior if the Scarab runtime, model artifact, schema validation, or required messages are unavailable.

## Target feature set

1. Scarab on C4:
   - Use the official on-device Scarab artifact and exact model metadata/input/output contract.
   - Use QCOM/tinygrad runtime only; remove Chestnut/eGPU selection and Jetson/JetLink dependencies from this test configuration.
   - Keep camera capture, calibration, frame synchronization, and device-specific warp compatible with C4.
   - Do not guess or synthesize model output tensor names, dimensions, quantization, metadata, or artifact hashes.

2. End-to-end lateral decisions:
   - Consume Scarab's planned path/curvature/action output through the official 1.0 action extraction and smoothing semantics.
   - Preserve Hyundai EV6 actuator interface, torque/angle safety limits, steering ratio calibration and panda safety.
   - Do not retain a competing Carrot lateral planner as the primary decision source; keep only required vehicle-specific constraints and a rollback switch.

3. Autospeed and end-to-end longitudinal decisions:
   - Use Scarab's desired acceleration and stop intent as a first-class source.
   - Port official 1.0 scene-speed behavior: red-light stopping, green-light departure, curve speed, and surrounding-traffic speed adaptation as represented by the model's plan/action.
   - Treat the driver's set speed as a maximum cap, not as a speed target that overrides scene planning.
   - Port the 1.0 driving-personality semantics: Relaxed follows model default; Standard/Aggressive boost acceleration only when the model is not planning to slow down. Braking, curves, stop signs, and red lights remain model-led.
   - Retain the EV6's required longitudinal actuator integration and safety constraints; remove conflicting Carrot cruise/coast/ATC decisions from the primary path in this test branch rather than layering two independent speed planners.

4. Smart lead planner:
   - Port the official three-stage model lead -> radar association -> model/radar trajectory fusion.
   - Preserve the Carrot radar hardware interface only where required to produce trustworthy physical tracks.
   - Fuse predicted lead acceleration with radar state; retain conservative radar fallback when model confidence is weak or hard braking is required.
   - Ensure lead ordering/identity, probability filters, timestamps, radar delay, and modelProb semantics are verified before enabling.
   - Avoid running two competing radarState publishers.

5. Traffic lights and scene cues:
   - Do not build a separate traffic-light detector unless the official Scarab interface requires one. The 1.0 model is trained to use visual cues such as traffic-light state, brake lights, road geometry, and surrounding vehicles in its future predictions.
   - Ensure the model's action/plan and smart-lead fusion are actually connected to the longitudinal controller. Merely loading Scarab does not activate these behaviors.

6. AGNOS 20 (explicitly deferred by the user on 2026-12-17):
   - Keep the existing CarrotPilot AGNOS version and manifests unchanged.
   - Do not port AGNOS 20 images, manifests, updater logic, partition layouts, bootloader, or system changes in this workstream.
   - Reconsider the OS upgrade only after Scarab, openpilot 1.0 driving behavior, and EV6 compatibility have passed source, replay, and parked-C4 validation.

7. Safety and compatibility:
   - Keep Hyundai EV6 HDA2 vehicle identification, CAN-FD, longitudinal control integration, panda safety model, actuator limits and diagnostic paths.
   - Port upstream Panda self-check / duplicate safety decision work only as a separately reviewed firmware project with EV6 safety regression tests.
   - Exclude driver sleep detection / sleep warning by explicit user request.

## Integration sequence

A. Use the Scarab ONNX already packaged in the CarrotWIP source branch, with the pinned model SHA-256 and exact output contract. Verify the actual ONNX hash during C4 preparation and compare provenance against comma's official model card/release. A separately signed comma download URL/manifest has not yet been identified; do not substitute N16 or invent a catalog entry.

B. Build a Scarab-only C4 runtime path behind an experimental parameter. Remove eGPU/Jetson code paths from this test branch's runtime selection, while leaving unrelated original branches unchanged.

C. Port official model message filling and action extraction. Verify all schema fields and array sizes against the actual artifact metadata.

D. Port official radar/model lead association and smart-lead trajectory fusion. Start disabled until replay proves identity alignment and safe fallback.

E. Port full Autospeed and personality selection into the longitudinal planning path. Avoid simultaneous control by legacy Carrot cruise/ATC/e2e selection logic.

F. Port end-to-end lateral action semantics while retaining EV6-specific actuator and safety constraints.

G. Keep AGNOS 20 completely out of this implementation; preserve the currently installed CarrotPilot AGNOS version.

H. Run static checks, unit tests, model output shape tests, route replay, Hyundai EV6 CAN/safety tests, and parked C4 validation before any road test. Road testing is not a substitute for replay or safety validation.

## Boot-time and build performance requirements

- Do not trigger a full model compilation on every boot.
- Model artifact and warp artifacts must be versioned/cached and validated by content hash.
- Normal boot should only load prebuilt artifacts; missing or mismatched artifacts should produce a clear error and safe fallback.
- Preserve incremental build caches and avoid unnecessary rebuild dependencies.
- Measure cold build, incremental build, and normal boot separately.

## Current implementation status (2026-12-17)

<badge color="success">Source code committed to the test branch</badge>

- Scarab model file added at `openpilot/selfdrive/modeld/models/scarab.onnx` (69,699,274 bytes; Git blob `09ce5b4aadb7132b36237a59debfe76599100d03`). The CarrotWIP runtime pins expected model SHA-256 `586696c9557db8523c1bf47d21e6dcb6bfd7a6076eab39e550dbaa21cf80840c`; the C4 compiler verifies it before compilation.
- The pinned tinygrad source archive is included at `openpilot/selfdrive/modeld/runtimes/tinygrad-9ae5c0bd3d41b172e156ad3298b7be17d9321afe.tar.gz` (11,799,278 bytes) with a pinned archive checksum.
- Added the isolated Scarab adapter, model worker, runtime, and preparation path. The model runs on the C4's internal QCOM backend; no eGPU, Jetson, Chestnut, or Springbok is required for this path.
- Added an internal-model setting: `0 = CD210`, `1 = Scarab`. CD210 is the safe default; Scarab is opt-in only after the user explicitly selects it. Selection is frozen for a boot, and a failed Scarab preparation/load falls back to CD210 for that boot.
- `modeld` now prepares the selected internal model and loads Scarab through the worker. The compiled PKL and runtime extraction are cached; subsequent boots skip compilation when the cache identity matches. The first Scarab use on a device can still require a one-time compile (up to the guarded 600-second timeout).
- Ported official 1.0 model/radar lead trajectory fusion into the Carrot MPC interface. DPathRadar's `leadOne` is explicitly matched to `modelV2.leadsV3[0]`; fusion is applied only to that primary lead, only when its output is a physical radar track and `modelProb > 0.5`. DPathRadar's `leadTwo` is a separately selected cut-in/physical track, not model lead one, so it remains radar-only until a separate identity association is implemented. The MPC retains a conservative radar trajectory under hard braking. Fusion is enabled only when Scarab is the frozen boot selection.
- Scarab selection forces the planner into the model-led `blended` path even when Carrot's ordinary ACC mode is selected. In this mode, the model trajectory/action drives scene-speed decisions and the set speed remains a maximum cap. Carrot's fast liveTracks radar overlay and stopping-lead filter are bypassed so they cannot replace the model/radar association.
- Added official 1.0 curve-speed and personality acceleration shaping. Curve deceleration uses the branch's calibrated `liveParameters.roll`; Relaxed/More Relaxed add no acceleration boost, Standard and Aggressive add the official gated boost only when the model plan is running ahead and no curve slowdown is active.
- The existing lateral path already consumes `modelV2.action.desiredCurvature` in its laneless path and uses modelV2 geometry/lane outputs in lane planning; no separate lateral-controller replacement was needed in this source pass.
- Added unit-test sources for the Scarab worker interface, boot-frozen selection/fallback, and model/radar lead fusion (including low-confidence and vision-only radar gating), plus runtime/alias/model validation scripts. They have not been run.
- These changes are committed on `work/ev6-scarab-agnos20-op1`; the active C4 branch and the original source repository remain untouched.

## Remaining blockers / truth status

- The model file and runtime are present in the test branch, but the actual ONNX bytes have not yet been downloaded into a local build environment or compiled on a C4. The pinned SHA-256 is checked by the code at runtime; it has not been independently recomputed in this session.
- Scarab model loading, Autospeed mode selection, curve/personality shaping, and smart-lead fusion are source-integrated but not yet unit-tested, replay-tested, or C4-tested.
- The full openpilot 1.0 planner is not a wholesale replacement: the existing Carrot MPC and vehicle-specific longitudinal wrapper remain. The Scarab path uses the model action/plan, curve-speed offset, personality boost, cruise cap, and model/radar lead fusion, but it still needs replay comparison against official 1.0 to verify equivalent behavior and identify any residual Carrot overrides.
- The lateral action path is connected through the existing modelV2 action/geometry flow, but the Scarab model must still be validated against the EV6's steering limits, actuator delay, lane modes, and CAN-FD behavior.
- AGNOS 20 is deferred by the user; no AGNOS manifest, updater, partition, or OS changes are in scope. No Panda firmware or active C4 installation has been changed.
- The currently available GitHub file-edit interface does not provide a full checkout, shell, model build, replay, or unit-test runner. GitHub source commits are not evidence that compilation or runtime validation passed.

## Acceptance criteria

- C4 runs Scarab natively without eGPU, Jetson, Chestnut, or Springbok dependencies.
- Model-driven lateral path and longitudinal scene-speed decisions are active and traceable.
- Red/green light behavior, curve speed, surrounding-traffic speed, model/radar lead fusion, and personality semantics follow the official 1.0 path where the EV6 platform supports them.
- Set speed is respected as a maximum cap.
- Existing Carrot legacy decision paths cannot silently override Scarab decisions.
- EV6 actuator/safety integration remains intact and tested.
- Existing AGNOS remains unchanged throughout this workstream. Any later AGNOS 20 upgrade requires a separate user-approved project and boot/update/rollback validation.
- Sleep warning remains excluded.
- Normal reboot does not trigger a full compile.


## Build-cache correction (2026-12-17)

The Scarab compile cache identity was narrowed. Every boot verifies the actual ONNX SHA-256 against the pinned model digest, but runtime-only edits to the worker, adapter, generic runtime wrapper, or model-selection code no longer invalidate the compiled PKL. The cache identity is based on the model digest, pinned tinygrad revision/archive checksum, QCOM device, camera resolutions, explicit compile-contract version, and C4 NV12 layout source. Bump `COMPILE_CONTRACT_VERSION` only when the serialized compiled graph, compiler invocation, or warp format changes. The compiler now reuses the persistent `.cheddar-runtime` directory under `models/` rather than extracting a second copy under the temporary output directory. This is a source-level correction; the new tests have not yet been run on a build host or C4.


## Continuation audit (2026-12-17, after user resumed work)

- Current test-branch head before this note: `083bca2aa171ae7dd8659d4fdba802a3de998865`. The branch was 53 commits ahead and 4 commits behind `bin9208/carrot-rust-dev`; the four newer base-branch commits changed only `rust/tools/device_build.sh`.
- Ported the current base-branch `rust/tools/device_build.sh` into this test branch in commit `bb0648640cf3b04607a8a0de6a67c3a21b1c9780`. This brings in the durable `/data/openpilot-build/device-built` stamp, migration from the old stamp using the last successful build log, and the latest build-script fixes. It does not prove C4 build performance; device-side cold/incremental/normal-boot timing is still required.
- Rechecked the source `ajouatom/openpilot:carrot-wip` at commit `d572736421ec8c156ba3fda195bde73468c9679a`. Its Scarab artifact is the same Git blob as this branch (`09ce5b4aadb7132b36237a59debfe76599100d03`, 69,699,274 bytes), and its Cheddar adapter/model files match the copied files. The upstream CarrotWIP implementation exposes Scarab as an internal model through `openpilot/common/big_model_catalog.py` (`INTERNAL = {'cd210': 'CD210', 'scarab': 'Scarab'}`) and stores a boot-frozen selection in its model-selection files.
- This test branch currently uses a dedicated `InternalDrivingModel` Params key and a custom `internal_model_selection.py`; it does not yet port CarrotWIP's `big_model_catalog` selection/storage/UI contract. The settings UI now defaults to CD210 (`0`), matching CarrotWIP's safe internal-model fallback. The separate selector implementation still needs a deliberate decision before claiming full UI/storage parity.
- CarrotWIP's `docs/cheddar_model_review_20261118.md` records a historical TICI comparison for the matching-upstream Cheddar/Scarab path: mean 41.26 ms, p95 49.60 ms, max 65.74 ms, with 22/500 calls over 50 ms. This is not a C4 measurement and excludes real camera synchronization and concurrent onroad load. It is a warning that C4 20 Hz timing must be measured before enabling Scarab for driving.
- GitHub Actions has no push workflow run associated with the current test-branch HEAD. No Python tests, ONNX runtime checks, replay, C4 build, or C4 execution have been run from this session.
- A source-level review found the current branch intentionally forces Jetlink mode OFF when the isolated Scarab worker is selected; Jetlink's external warp callback is therefore not invoked in that mode. Do not remove or alter the separate eGPU/Jetlink path without a distinct requirement.
- AGNOS 20 remains explicitly excluded. Do not edit AGNOS manifests, updater, partitions, bootloader, or system image as part of this port.


## Normal-startup / first-use compile guard (2026-12-17)

- Scarab remains opt-in; CD210 (`InternalDrivingModel=0`) is the default in both Params and the settings catalog.
- Normal `modeld` startup now calls `prepare()` in non-explicit mode. If the compiled artifact is missing or stale, it freezes CD210 for that ignition and returns immediately; it never performs the potentially long first-use compile inline with normal startup, even when the vehicle is currently parked.
- A deliberate offroad preparation is available through the module entry point: from the repository root, with the project's Python environment and `PYTHONPATH=.`, run `python3 openpilot/selfdrive/modeld/internal_model.py`. The script invokes `prepare(explicit=True)`; it refuses to compile if `IsOnroad` is true. A reboot is required before the newly compiled Scarab model is selected.
- If the isolated Scarab worker fails after successful compilation, the current ignition falls back to CD210 but retains the compiled artifact/stamp. This prevents repeated expensive recompilation after a worker/runtime problem. Cache removal should be a deliberate offroad recovery after diagnosing the cause.
- Added a unit test asserting that normal modeld startup never installs the runtime or compiles a missing model. This test has been authored but not executed in this GitHub-only session.
