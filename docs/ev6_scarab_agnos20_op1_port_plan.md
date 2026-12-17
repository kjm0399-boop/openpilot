# EV6 Scarab / openpilot 1.0 full-stack test branch plan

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

6. AGNOS 20:
   - Port the official C4 AGNOS 20 image/manifest and required updater semantics as a separate gated stage.
   - Retain Carrot's resumable downloads, digest-bound confirmation, update lock, retries, and rollback safeguards where compatible.
   - Validate C4 partition layout, boot chain, A/B slot behavior, Qualcomm GPU/HTP, cameras, USB, Panda, Wi-Fi/Bluetooth and thermal behavior before any flash.
   - Do not flash or replace the current C4 OS during source-only development.

7. Safety and compatibility:
   - Keep Hyundai EV6 HDA2 vehicle identification, CAN-FD, longitudinal control integration, panda safety model, actuator limits and diagnostic paths.
   - Port upstream Panda self-check / duplicate safety decision work only as a separately reviewed firmware project with EV6 safety regression tests.
   - Exclude driver sleep detection / sleep warning by explicit user request.

## Integration sequence

A. Obtain and verify official Scarab artifact distribution, signed/official provenance, hashes, exact metadata, and C4 compatibility. This is a hard gate; do not use N16 or fabricate a model catalog entry as a substitute.

B. Build a Scarab-only C4 runtime path behind an experimental parameter. Remove eGPU/Jetson code paths from this test branch's runtime selection, while leaving unrelated original branches unchanged.

C. Port official model message filling and action extraction. Verify all schema fields and array sizes against the actual artifact metadata.

D. Port official radar/model lead association and smart-lead trajectory fusion. Start disabled until replay proves identity alignment and safe fallback.

E. Port full Autospeed and personality selection into the longitudinal planning path. Avoid simultaneous control by legacy Carrot cruise/ATC/e2e selection logic.

F. Port end-to-end lateral action semantics while retaining EV6-specific actuator and safety constraints.

G. Port AGNOS 20 as a separate release/OS milestone after source and runtime validation.

H. Run static checks, unit tests, model output shape tests, route replay, Hyundai EV6 CAN/safety tests, and parked C4 validation before any road test. Road testing is not a substitute for replay or safety validation.

## Boot-time and build performance requirements

- Do not trigger a full model compilation on every boot.
- Model artifact and warp artifacts must be versioned/cached and validated by content hash.
- Normal boot should only load prebuilt artifacts; missing or mismatched artifacts should produce a clear error and safe fallback.
- Preserve incremental build caches and avoid unnecessary rebuild dependencies.
- Measure cold build, incremental build, and normal boot separately.

## Current blockers / truth status

- Source-level official v1.0 and Carrot comparison exists in the companion audit notes.
- Official Scarab model artifact and its signed distribution/hash are not yet located/verified in the inspected public source. The official v1.0 SCons file inspected in the source still compiles the legacy `driving_supercombo.onnx` to `driving_tinygrad.pkl`; this does not establish that the public source tree contains the Scarab weights. The release announcement confirms Scarab exists, but artifact acquisition remains a hard gate.
- The existing Carrot branch already has `leadsV3` message transport, but its custom MPC does not yet consume and fuse model lead acceleration trajectories like upstream 1.0.
- No source code, model catalog, AGNOS manifest, Panda firmware, or active C4 installation has been changed as part of this planning document.
- The currently available GitHub file-edit interface does not provide a full checkout, shell, model build, replay, or unit-test runner. This document records the implementation target; it is not a claim that code integration or validation is complete.

## Acceptance criteria

- C4 runs Scarab natively without eGPU, Jetson, Chestnut, or Springbok dependencies.
- Model-driven lateral path and longitudinal scene-speed decisions are active and traceable.
- Red/green light behavior, curve speed, surrounding-traffic speed, model/radar lead fusion, and personality semantics follow the official 1.0 path where the EV6 platform supports them.
- Set speed is respected as a maximum cap.
- Existing Carrot legacy decision paths cannot silently override Scarab decisions.
- EV6 actuator/safety integration remains intact and tested.
- AGNOS 20 is installed only after separate boot/update/rollback validation.
- Sleep warning remains excluded.
- Normal reboot does not trigger a full compile.
