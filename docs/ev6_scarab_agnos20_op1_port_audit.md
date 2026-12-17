# EV6 / CarrotPilot: openpilot 1.0, Scarab, and AGNOS 20 port audit

Date: 2026-12-17
Target base: `bin9208/carrot-rust-dev`
Working branch: `work/ev6-scarab-agnos20-op1`
Base commit: `234468f26e44dfff164b49b88ff615f9fde618f1`

## Scope and safety boundary

This is an integration audit, not a claim that a new model or OS is ready for the vehicle. Do not flash AGNOS, replace model weights, change the active C4 branch, or enable new longitudinal behavior based on this document. Preserve the existing CarrotPilot vehicle/safety policy and EV6 changes while porting upstream pieces in isolated stages.

## Pinned upstream release

- Official repository: `commaai/openpilot`
- Official tag: `v1.0`
- Exact tag commit: `8773a6b3f7a92479638e2e97829a10d067f61e27`
- Commit date: 2026-12-14 UTC; official 1.0 release announcement is dated 2026-12-15.
- Official source tree: `85d3e8a09b5a094f98c4a6a14fa89ad1f9797147`
- The working Carrot branch base is a separate repository/history. A direct GitHub compare between the Carrot commit and upstream tag is not available as a same-repository compare; do not treat unrelated histories as a clean merge.

## Verified baseline in the Carrot Rust branch

- `openpilot/common/version.h`: `COMMA_VERSION "0.11.1"`.
- `openpilot/system/hardware/tici/agnos.json` and `agnos-tici.json`: custom AGNOS 19.8 Carrot Bluetooth build manifests; C4/C3X points at `agnos-19.8-carrot-bt1` boot/system images.
- `openpilot/selfdrive/modeld/model_catalog/catalog.json`: Carrot's external model catalog includes N16 Nav, MD v3, Flip Flop, Light speed, and Light speed 2. There is no Scarab entry in the repository tree.
- `openpilot/selfdrive/modeld/model_catalog/n16.json`: N16 has a legacy generic model contract with `new_img=(2,6,128,256)`, navigation inputs, recurrent queues, and an output vector of 18,580 values.
- `openpilot/selfdrive/carrot/traffic_stop.py`: Carrot has its own signal-stop obstacle shaping and stationary model-lead matcher. This is not the upstream 1.0 smart-lead planner.
- The current Rust branch has JetLink / external GPU runtime integration. The latest base commit message concerns Jetson model catalog and diagnostics; that work must remain intact.
- The recursive tree inventory shows the Carrot fork is much larger than the upstream 1.0 tree (13,197 versus 1,396 entries at the inspected commits), including the vendored `opendbc_repo`, Rust/Carrot modules, and generated/custom files. A wholesale upstream tree replacement is therefore unsafe.

## Official openpilot 1.0 findings

Primary sources:
- https://blog.comma.ai/1.0release/
- https://blog.comma.ai/1.0release-model-card/
- https://github.com/commaai/openpilot/tree/v1.0

The official release notes dated 2026-12-15 describe:
- openpilot version 1.0 and autospeed as the default end-to-end longitudinal policy;
- Scarab as the distilled on-device model (27.9M pre-training parameters; FastViT-T12 encoder), while Springbok is the large Chestnut model;
- the smart lead planner fusing model predictions (including visual cues such as brake lights and traffic lights) with radar;
- AGNOS 20 for comma four and comma 3X, with a 2.1 GB system image versus 4.7 GB and an advertised 3x boot improvement;
- expanded panda runtime self-checks and duplicated safety decisions.

The model card specifies two 512x256 YUV frames from each road view (narrow and wide), a temporal policy attending to the previous two seconds, and outputs including a 10-second plan, lane/road-edge predictions, lead probability and future lead state, lateral/longitudinal action, and hard-brake probabilities. The release notes explicitly say visual cues are fused with radar in the lead planner; this is not merely a UI feature or a separate traffic-light detector toggle.

### Upstream files inspected

At the pinned `v1.0` tag:
- `openpilot/selfdrive/modeld/modeld.py`: official model runtime uses tinygrad and its model artifact/JIT loading path; it is not the Carrot N16/JetLink catalog adapter.
- `openpilot/selfdrive/controls/lib/longitudinal_planner.py`: upstream planner combines MPC, cruise, and end-to-end acceleration candidates; consumes `modelV2`, `radarState`, curve-speed and accel-boost logic.
- `openpilot/selfdrive/controls/plannerd.py`: planner process wiring and message subscriptions.
- `openpilot/common/version.h`: official version is `1.0`.
- `openpilot/common/hardware/comma/agnos.json` and `openpilot/system/hardware/tici/agnos.json`: official partition manifests carry concrete boot/system image URLs, hashes, A/B flags, and device hashes. The upstream system partition is marked sparse and A/B-enabled; it is not safe to transplant a manifest without the matching updater/device assumptions.
- The upstream recursive source tree does not expose a standalone path named Scarab, Autospeed, or smart-lead planner. Scarab is delivered through the model runtime/artifact path and planner behavior is integrated into the runtime/planner code, so the exact artifact acquisition and model-loading code must be traced before writing an adapter.

## Compatibility assessment

### Scarab: not a drop-in replacement

The current branch's N16/Light-Speed model pipeline and Scarab are materially different contracts. The repository currently has no Scarab model catalog entry, artifact manifest, model parser contract, or explicit Scarab runtime selection. The official model card's encoder, temporal policy, input dimensions, output semantics, and action head differ from the legacy N16 generic artifact interface.

Required port work:
1. Pin the exact official 1.0 source commit and Scarab artifact metadata (hash, size, runtime/backend, license/redistribution terms).
2. Trace the official model artifact download, verification, load, preprocess, and runtime selection path, then port the Scarab inference path for C4's Qualcomm GPU, including memory/runtime requirements and recurrent temporal state.
3. Port output decoding and map the new policy/action and lead predictions into Carrot's existing message and planner interfaces.
4. Add strict model contract checks (tensor names, shapes, dtypes, output dimensions, finite values, frame cadence, recurrent-state reset) and fail closed to the existing model if any check fails.
5. Keep the Carrot/EV6 vehicle-control, CAN safety, Panda firmware, and steering behavior unchanged during the first model integration.
6. Run offline replay and regression tests before any parked-device smoke test; no road test is implied by successful loading.

### Brake-light / traffic-light and lead prediction

The official release describes these as visual scene cues learned by the driving model and consumed by a radar/model smart lead planner. Existing Carrot `traffic_stop.py` handles signal-stop distance and queued stationary model-lead matching, but does not prove compatibility with Scarab's lead prediction tensors or reproduce the upstream smart-lead MPC fusion.

Port the upstream lead prediction semantics and planner logic as a separate layer. Preserve Carrot's signal-stop behavior initially; avoid double-counting lead obstacles or replacing the EV6's existing SCC/radar policy without a replay-backed comparison. Add tests for red-to-green release, lead braking, stationary queues, radar dropout, low-confidence model lead, stale frames, and conflicting radar/model trajectories.

### AGNOS 20

The current branch is pinned to a custom AGNOS 19.8 manifest. Official openpilot 1.0's AGNOS 20 is a C4/3X OS transition, not a normal Python package update. The official manifests include per-partition URLs, hashes, device hashes, sparse/full-check flags, and A/B metadata. The current Carrot manifest points to custom boot and system images and carries Carrot-specific update/cache/confirmation logic.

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
- The official 1.0 tag and exact commit SHA are now pinned above.
- Inspected the official model runtime, longitudinal planner, planner process, version file, and both AGNOS manifests.
- Confirmed that official upstream does not provide a simple standalone Scarab file or a single Autospeed module to copy; this is a coordinated model-runtime/planner integration.
- No driving code, model selection, AGNOS manifest, active branch, or existing branch has been modified in this audit update.
- Next engineering step: trace official model artifact acquisition/loading and exact Scarab runtime contract, then compare the full modeld/planner dependency graph against the Carrot fork before implementing the isolated adapter.


## Follow-up source comparison (2026-12-17)

A direct file-level inspection of upstream v1.0 versus the Carrot working branch found an important compatibility constraint:

- Upstream v1.0 `modeld/helpers.py` selects the standard tinygrad artifact `driving_tinygrad.pkl` for the C4/QCOM path and `big_driving_tinygrad.pkl` for Chestnut; the backend selection is directly QCOM/AMD.
- The Carrot Rust branch's `modeld/helpers.py` is already substantially customized for USB eGPU: it resolves a model by SHA-256 manifest, uses `big_model.active_manifest()`, validates model files, handles USB SuperSpeed/PCIe enumeration, and chooses separate QCOM/AMD input devices. This is part of the JetLink/eGPU work and must not be replaced by upstream v1.0's simpler helper.
- The official v1.0 `modeld/constants.py` does not declare the same input/state contract as the Carrot fork. Carrot has additional explicit temporal/context inputs and action/lateral planner widths (for example `N_FRAMES`, `MODEL_CONTEXT_FREQ`, `FEATURE_LEN`, `ACTION_WIDTH`, and `LAT_PLANNER_SOLUTION_WIDTH`). This confirms that a version-number bump or model catalog entry alone cannot make Scarab compatible.
- The official updater imports `openpilot.common.hardware.comma.agnos` and installs from `openpilot/system/hardware/comma/agnos.json`. The official manifest is not the same path as the Carrot branch's active `openpilot/system/hardware/tici/agnos.json`.
- The official v1.0 C4 AGNOS manifest and the Carrot AGNOS 19.8 manifest have different boot-critical partition hashes (including xbl and abl). They are not interchangeable. The official system partition is A/B and sparse, with its own compressed and raw hashes. Do not copy these values into the current manifest without the matching updater and exact device target.

Engineering consequence: the next implementation unit must be a compatibility layer that preserves Carrot's existing model-manifest/eGPU path and adapts only the C4 on-device model route. Separately, AGNOS 20 needs a device-targeted manifest/updater branch with explicit rollback tests; the existing C4 manifest must remain untouched until image provenance and target hardware compatibility are proven.

## Deep comparison: model runtime, planner ownership, Panda dependency (2026-12-17)

### Model runtime / output contract

The official v1.0 `modeld.py` is 490 lines in the inspected blob; the Carrot Rust branch's version is 580 lines. This is not a simple additive diff:

- Upstream imports and owns tinygrad `Device` / `Buffer` / `CapturedJit` setup, model pickle loading, and the Chestnut (AMD) path.
- Carrot owns `compile_modeld` queues, camera-pair synchronization, JetLink runtime/warp, USB eGPU discovery and PCIe retry handling, runtime diagnostics, and its own model output-to-action path.
- Carrot also includes EV6/Carrot-specific action handling, including `vEgoStopping`, a separately smoothed desired velocity, and dynamic lateral smoothing based on model uncertainty.
- The output parser is almost identical at the inspected revision, except Carrot permits `out_shape=None` for MDN parsing while upstream defaults to an empty tuple. This parser alone does not implement Scarab support; the runtime tensors and model contract are the larger compatibility boundary.

**Decision:** preserve the Carrot modeld and JetLink runtime. Implement Scarab as a separate model backend/adapter behind a disabled-by-default selection gate, rather than replacing modeld.py or the existing model manifest logic.

### Longitudinal planner / Autospeed ownership

The official v1.0 `longitudinal_planner.py` is 149 lines in the inspected blob; Carrot's is 460 lines. Their responsibilities overlap but the Carrot planner has significant independent policy:

- Official planner owns the upstream cruise/end-to-end/MPC arbitration, curve-speed and acceleration-boost behavior.
- Carrot owns radar-track persistence, cut-in pre-deceleration, lead-preview timing/rate limiting, turn acceleration limiting, cruise coasting, Carrot manual-control handling, and EV6-specific planner behavior.
- Carrot's `plannerd.py` is 192 lines versus upstream's 41 lines. Carrot combines lateral and longitudinal planning, CarrotPlanner, fast radar overlays, stopping-lead filtering, runtime diagnostics, and a custom event clock for Hyundai radar/liveTracks.
- This is a process architecture difference, not just a few extra parameters. Replacing upstream plannerd or longitudinal_planner wholesale would discard Carrot behavior and could change the EV6's SCC/ATC interaction.

**Decision:** do not transplant the upstream planner file. Extract and port only the specific v1.0 model/radar lead-fusion semantics after identifying the corresponding upstream data fields and the Carrot equivalents. Keep current Carrot ATC/SCC arbitration unchanged until offline log replay proves behavior.

### Panda / safety dependency

- Upstream openpilot v1.0 pins Panda as a Git submodule at commit `2ac5253ddb7f7533b7f082796cb7016ef71fdd1e`.
- The inspected Carrot fork vendors Panda as an in-tree directory (tree `e7c7f369de2997ccb5e4cfc89ed7c233e665b777`) and has a substantially different file inventory/layout from the upstream Panda commit.
- The official Panda tree contains newer self-test and HITL test paths (including `board/drivers/self_test.h`, `board/stm32h7/self_test.s`, and `tests/hitl/test_6_safety.py`) that do not appear at the same paths in the Carrot Panda tree.
- Therefore, the official release's duplicated safety-decision/self-check changes cannot be treated as openpilot-only code. They require a separately reviewed Panda firmware port, exact board target/build checks, safety tests, and a version-compatible host/Panda protocol.

**Decision:** do not replace the vendored Panda directory or flash a new Panda image as part of a model/planner change. First compare the precise safety implementation and host protocol, then port the safety checks independently and retain the existing EV6 Hyundai safety behavior.

### Source-diff status

The comparisons above are source-level inventories and code-structure findings. No runtime benchmark, model inference, unit test, replay, Panda firmware build, or AGNOS image build has been executed. The working branch remains an audit/port-preparation branch; no active driving code or AGNOS manifest was changed by this follow-up.


## Model artifact and driver sleep-detection follow-up (2026-12-17)

### Scarab artifact acquisition is not present as a simple catalog entry

- The official v1.0 `modeld/models/README.md` only documents viewing ONNX networks; the official model runtime loads a precompiled tinygrad pickle from `modeld_pkl_path()`.
- The official C4/QCOM path expects `driving_tinygrad.pkl`; Chestnut uses `big_driving_tinygrad.pkl`. The model runtime reads input specs, output specs, recurrent state pairs, and output-slice metadata directly from that artifact.
- The Carrot fork's N16 catalog instead points at an external manifest and declares a different tensor contract, with a custom Jetson spec/release path for the external runtime. No official Scarab artifact URL, signed manifest, SHA-256, file size, or QCOM runtime compatibility artifact was found in the inspected v1.0 source tree.
- Therefore, do not invent a Scarab catalog entry or reuse N16's manifest. Before code integration, the exact official Scarab artifact distribution and device-specific artifact need to be identified and verified. If comma does not publicly expose the artifact or its redistribution terms, the safe path is an adapter against a legitimately obtained official artifact, not mirroring model weights into this fork.

### Always-on sleep warning is a separate driver-monitoring integration

- The official v1.0 driver-monitoring process emits a `sleepProb` field from the `sleep_prob_<suffix>` model output, alongside eye, face, sunglasses, and phone probabilities.
- This is not implemented by the driving Scarab model or the longitudinal planner. It requires a compatible driver-monitoring model artifact, output parser, and warning/state logic that can remain active while openpilot is disengaged.
- The Carrot branch's driver-monitoring path must be compared independently before enabling the always-on behavior; simply adding a sleep probability field does not establish that the warning is active offroad or that power/thermal policy is safe.

### Updated implementation gate

The first source-code change should not be a model catalog edit. It should be a non-driving compatibility/provenance layer that:
1. represents a Scarab artifact only when an exact trusted manifest (URL, SHA-256, size, tensor schema, target backend) is available;
2. rejects missing, untrusted, or mismatched artifacts before model initialization;
3. keeps the current Carrot model selected by default and does not alter planner outputs;
4. includes parser/unit tests using synthetic tensor metadata and invalid-artifact cases.

No model weights or trusted official Scarab artifact metadata were found in the public source tree inspected for this audit, so no Scarab runtime or catalog entry was added.


## User scope decision and subsequent source integration (2026-12-17)

The user explicitly deferred AGNOS 20. This supersedes the earlier recommendation to prepare an AGNOS 20 milestone: keep the existing CarrotPilot AGNOS version and manifests unchanged; do not modify OS images, manifests, updater, partition layout, bootloader, or flashing behavior in this workstream. Revisit only after Scarab and EV6 driving behavior are validated, and only as a separately approved project.

The user also pointed out that Scarab is already selectable in the CarrotWIP branch. Follow-up inspection confirms that CarrotWIP carries the Scarab implementation under the historical internal module name `Cheddar` (including `cheddar_model.py`, `cheddar_runtime.py`, `cheddar_adapter.py`, and `cheddar_worker.py`). The test branch uses the same naming and pins the Scarab ONNX digest/checkpoint/runtime revision. The name `Cheddar` is an internal code/module label here, not evidence of a different model. The actual model bytes have not been independently rehashed in this session, and the model has not been compiled on a C4.

The test branch now contains the Scarab ONNX artifact, pinned tinygrad archive, isolated QCOM-capable worker/runtime, boot-frozen model selection with CD210 fallback, and source-level connections for model/radar lead fusion and model-led longitudinal planning. These are source integrations only. No build, unit test, replay, parked C4 execution, or road test has been run. Do not describe the branch as ready for driving.

A build-cache correction was added after review: each boot verifies the ONNX SHA-256 against the pinned model digest, while routine edits to the inference worker, adapter, generic runtime wrapper, or model-selection code no longer invalidate the compiled Scarab artifact. The cache identity is pinned to the model digest, tinygrad revision/archive checksum, backend, camera resolutions, explicit compile-contract version, and C4 NV12 layout. The contract version must be bumped if the serialized compiled graph, compiler invocation, or warp format changes. Tests covering this cache policy were added but have not been executed.

The active C4 installation on `bin9208/carrot-rust-dev`, the original `ajouatom/openpilot` source repository, and the existing AGNOS version remain untouched.


### Scarab readiness gate correction (2026-12-17)

Source review found a startup race: planner processes could observe the requested Scarab selection before the internal worker had successfully initialized, then enable Scarab-only MPC fusion while modeld was still preparing or had already fallen back to CD210. The selector now freezes the requested model on first access, exposes a separate `is_ready()` state, and the planner/plannerd only enable Scarab-specific behavior after `CheddarModelState` has started, validated the checkpoint/output contract, and warmed its worker. A worker startup failure records CD210 fallback before Scarab-only planner logic can activate. A regression test covers pre-ready, ready, and fallback states. This is source-level coverage only; tests and C4 startup have not yet run.


### Jetlink compatibility guard (2026-12-17)

A further modeld integration check found that Carrot's Jetlink shadow warp callback expects an in-process native model exposing `WARP_DEV` and `warp_images()`. Scarab intentionally runs its QCOM warp inside an isolated worker and does not expose that interface. Calling Jetlink with Scarab selected could therefore fail when Jetlink mode is enabled. The test branch now forces Jetlink shadow mode OFF only while the isolated Scarab model is selected; for CD210 the existing live Jetlink setting remains dynamically read and unchanged. This does not flash or alter Panda/AGNOS, and does not affect the primary eGPU model loader. A worker-backed Jetlink warp bridge remains future work if the user later wants that combination.


## 2026-12-17 follow-up: runtime fallback and first-use compile safety

- Runtime review found that a Scarab worker failure after successful startup previously propagated out of modeld when no eGPU was active. The modeld loop now records the fallback and loads the native CD210 ModelState for the remainder of that ignition. If an eGPU first fails and the internal Scarab worker then fails too, it falls back to CD210 rather than repeatedly restarting modeld.
- First-use Scarab compilation can take several minutes. The previous flow called it synchronously from modeld startup, which could block the first onroad model publication. The flow now defers a missing-artifact compile while IsOnroad is true and uses CD210 for that ignition. An explicit offroad invocation of `python -m openpilot.selfdrive.modeld.internal_model` can compile the artifact; the next modeld start can then load Scarab. If an ignition was already deferred, the offroad invocation reselects Scarab before compiling.
- The model artifact and runtime cache are stored under `openpilot/selfdrive/modeld/models/`; the tracked `.gitignore` excludes the generated pickle, stamp, runtime directory, and temporary compile directories. The device updater's cleanup path does not run `git clean` on the worktree or remove this model cache. The device build script only deletes Rust runtime package staging and selected packaged internal-model directories under `rust/bin`, not the Scarab cache under `openpilot/selfdrive/modeld/models`.
- A selector regression test now covers deferred CD210 operation and offroad retry. These changes remain source-only: no test runner, C4 compile, replay, or parked-device runtime has been executed.


## Remaining acceptance blockers from static review

- The Rust dPath radar path confirms that `Model.primary_vision()` reads the first `leadsV3` entry and the primary `leadOne` is produced from that matched vision candidate. The Scarab lead-fusion mapping to `leadsV3[0]` is therefore structurally consistent for leadOne; leadTwo remains radar-only. This still needs replay validation against actual EV6 logs.
- A longitudinal integration blocker remains: while Scarab is ready, `LongitudinalPlanner` forces MPC mode to `blended`. In `LongitudinalMpc.update`, blended mode sets `stop_x` to 1000 m and builds its obstacle set from leads only, bypassing Carrot's explicit `stop_dist` / traffic-stop obstacle. Carrot's soft speed reduction still influences the cruise candidate, and Scarab's `action.shouldStop` is consumed, but neither proves that the existing Carrot red-light/stop-sign stop point remains enforced. This must be reconciled and replay-tested before any vehicle test.
- GitHub Actions reports no run for the current work-branch commits. The focused-validation workflow is configured only for pushes/PRs targeting `dev`, `dev-md`, or `main`, so the branch currently has no CI evidence.
- No Python unit tests, syntax suite, source build, Scarab compile, replay, parked C4 runtime, or road test has been executed in this session. The branch is not approved for driving.


## 2026-12-17: Carrot stop obstacle retained in Scarab blended MPC

- Fixed the confirmed longitudinal integration gap: `LongitudinalMpc.update()` no longer substitutes the 1000 m inactive-stop sentinel merely because the controller is in `blended` mode. The actual `carrot.stop_dist` is retained for both ACC and blended paths.
- Blended mode now adds a third MPC obstacle for the Carrot stop endpoint, using the same configured distance adjustment and smooth release behavior as ACC. Its cruise-safe reference is derived from the blended cruise target and the existing safe-obstacle-distance calculation. This preserves the Scarab model trajectory/cruise blend while keeping red-light, stop-sign, and user-requested stop endpoints in the MPC constraint set.
- The blended path now also uses `carrot.v_cruise`, which contains Carrot's existing soft stop-speed cap, rather than bypassing that cap with the unmodified planner cruise argument.
- Added focused unit tests for an active Carrot stop obstacle and for the inactive 1000 m sentinel remaining non-constraining. The test runner has not been executed; static inspection only. Replay against EV6 logs remains mandatory before C4 validation.


## Superseding implementation update (2026-12-17)

The initial audit above predates the isolated Scarab implementation and is retained as historical investigation. Its statements that the branch has no Scarab artifact/selection path and that no model code has been changed are no longer current.

- The test branch now contains the Scarab ONNX artifact (69,699,274 bytes; Git blob `09ce5b4aadb7132b36237a59debfe76599100d03`), pinned to SHA-256 `586696c9557db8523c1bf47d21e6dcb6bfd7a6076eab39e550dbaa21cf80840c`, plus a pinned tinygrad runtime archive, isolated worker, adapter, cache/preparation path, and model selection/fallback code.
- The Scarab artifact and key Cheddar adapter/model files were checked against `ajouatom/openpilot:carrot-wip` at `d572736421ec8c156ba3fda195bde73468c9679a`; the ONNX Git blob and the adapter/model file blobs match.
- The working branch now has a dedicated `InternalDrivingModel` selector. CD210 is the safe default; Scarab is opt-in. The selector is boot-frozen and falls back to CD210 on preparation or runtime failure. This is not yet the same persistence/UI implementation as CarrotWIP's `big_model_catalog.py` and its internal-selection JSON files; parity remains to be decided.
- The test branch includes preliminary Scarab model/radar fusion and model-led longitudinal path changes. These are source changes only and remain unvalidated.
- The latest base-branch `rust/tools/device_build.sh` was copied into the test branch to preserve the durable build stamp and current incremental-build fixes. This is intended to reduce unnecessary rebuilds, but no C4 measurement has been run.
- The CarrotWIP historical TICI review reports 41.26 ms mean, 49.60 ms p95, 65.74 ms max, and 22/500 policy calls over 50 ms for its matching-upstream Cheddar path. This is not C4 evidence and excludes full camera synchronization and onroad load; C4 real-time performance is an explicit acceptance blocker.
- No GitHub Actions run exists for the current test-branch head. No tests, replay, local build, C4 build, model warmup, or parked-device runtime validation has been executed from this session.

## Revised scope

The user explicitly deferred AGNOS 20 on 2026-12-17. Keep the currently installed CarrotPilot AGNOS version and all AGNOS manifests/updater/partition/bootloader files unchanged. The current workstream is limited to Scarab and openpilot 1.0 driving behavior, EV6 compatibility, test coverage, and the no-unnecessary-rebuild requirement. Any AGNOS 20 work requires a separate future decision after these validations pass.


## Latest static review update (2026-12-17)

- Current test-branch HEAD: `91bfb19c9a5edadbd106207964231cbb73ba82a0`. It is 65 commits ahead and 4 commits behind `bin9208/carrot-rust-dev`; the four base-only commits are fully represented by the copied build script, which has been byte-for-byte compared and matches the current base branch.
- Scarab selection intentionally remains a dedicated Params setting in this Rust branch. The CarrotWIP `openpilot/common/big_model_catalog.py` implementation is not present in this branch, and importing/copying it would pull in a broader external-model catalog/storage contract that is not required for the isolated internal Scarab experiment. Do not claim selector storage/UI parity with carrot-wip; the current UI setting is wired to Params and is boot-frozen by `internal_model_selection.py`.
- A further startup risk was removed: normal `modeld` startup no longer compiles Scarab inline, even when parked. Missing/stale cache defers to CD210 for that ignition. First-use compilation is explicit and offroad-only via the module entry point; reboot is required to select the prepared Scarab artifact.
- Scarab worker startup failures now retain the compiled artifact and stamp, avoiding repeated expensive recompiles on subsequent ignitions. The new regression test checks this behavior, and another test checks that normal startup does not invoke runtime installation/compilation.
- Static review confirmed `modeld` forces Jetlink mode 0 while the isolated Scarab worker is selected, so the incompatible Jetlink warp callback is not entered in that mode. The existing eGPU/Jetlink path is otherwise retained.
- The model-to-MPC path is wired through `LongitudinalPlanner.update(... model_v2=...)` only after Scarab worker readiness; only DPathRadar's matched primary physical lead is fused with model lead 0, while leadTwo remains radar-only. The current unit tests cover high-confidence fusion, low-confidence fallback, vision-only fallback, and preservation of Carrot stop obstacles.
- No GitHub Actions workflow runs are associated with the latest head. All tests described here are authored/source-reviewed but remain unexecuted. C4 build, runtime timing, replay, and EV6 vehicle acceptance are still mandatory blockers.


## Additional offline safety review (2026-12-17)

- Scarab catch-up frames now execute the recurrent policy to advance the model's temporal state, but CheddarModelState.run() returns None when prepare_only is set. This matches the native CD210 contract: a dropped camera frame does not publish a stale/late ModelV2 action.
- Worker warmup now runs the full Parser.parse_outputs() contract on three inference outputs before the parent marks the model ready. Missing output names, incompatible tensor lengths, and parser reshape errors therefore fail model startup and trigger the existing CD210 fallback instead of briefly enabling Scarab planner behavior.
- The modeld startup path now disables the Scarab selection for that ignition when a USB eGPU is active, because the eGPU owns the live model output. The Jetlink/Carrot eGPU path remains unchanged; Scarab planner mode is now keyed to the actual active model object rather than a standby internal fallback model.
- These are source-level corrections committed to the test branch. Unit tests, QCOM runtime, and real camera-frame behavior remain unexecuted because no build host or C4 session is online.


- Compared the Scarab action path against commaai/openpilot v1.0. The current Carrot implementation was deriving shouldStop from the predicted plan velocity even when Scarab supplied an action tensor. Scarab now uses the official v1.0 rule (ego speed below 0.3 m/s and raw model action acceleration below 0.1 m/s²); CD210 keeps its existing Carrot plan-based stop semantics. If the Scarab worker fails and modeld falls back to CD210, the v1.0-only stop rule is disabled for that ignition.
- Source comparison also reconfirmed that the branch's curve-speed and acceleration-personality shaping match the v1.0 formulas, with the Carrot-specific moreRelaxed personality retained as a zero-boost extension. This does not establish equivalent end-to-end behavior until replay testing.


## Offline build-cache source review (2026-12-17)

- Re-fetched rust/tools/device_build.sh from both bin9208/carrot-rust-dev and the working branch: identical blob SHA f82b319d86bf23c3f9c85ccedad8495fba04d517. The active base branch's current build-cache logic is therefore present unchanged in the test branch.
- Normal startup exits before Cargo when the durable /data/openpilot-build/device-built stamp matches HEAD and the launcher binary exists. After a source-only update, the native-input classifier skips Cargo when all installed binaries exist; plain .py, JSON settings, and docs are not classified as native inputs. C/C++/Rust/Cap'n Proto/Cython and build-script inputs do trigger the native build path.
- Cargo's target directory and SDK are persistent under /data/openpilot-build; CARGO_INCREMENTAL=0 disables incremental state files but does not discard Cargo's fingerprinted compiled outputs. The post-build sweep keeps outputs reported by Cargo's last successful JSON artifact stream and removes obsolete units; it does not run cargo clean.
- The device update helper stages the Git branch change only; device_build.sh performs the required native build on next startup. No full rebuild is implied by a pure Python Scarab/planner edit. Actual C4 timestamps are still required to prove this path is behaving correctly on the device.


## Official Scarab architecture cross-check

- The comma.ai openpilot 1.0 model card (updated 2026-12-15) describes Scarab as a FastViT-T12 encoder with one 512-dimensional token per frame, feeding a four-layer/eight-head causal temporal transformer over the previous two seconds. Inputs are two 512x256 YUV frames from each narrow and wide road view; outputs include a 33-point 10-second plan, lead forecasts, lane/road-edge estimates, and direct lateral/longitudinal acceleration actions.
- The current adapter explicitly requires the pinned 2580-value output contract and the three recurrent state tensors: state_img_q [2,5,6,128,256] uint8, state_desire_q [132,1,8] float32, and state_feat_q [128,1,512] float32. It feeds separate img/big_img camera views, desire, traffic convention, and independent action lookahead inputs. This is structurally consistent with the published dual-view, temporal, action-output description; it is not a substitute for running the exact artifact on C4.
- The test branch's ONNX artifact is pinned to SHA-256 586696c9557db8523c1bf47d21e6dcb6bfd7a6076eab39e550dbaa21cf80840c and checkpoint metadata 22843c35-4236-4971-bc3b-934fb0cddfc2/40960/b387361f-2abe-4fd3-b341-2f920dcd4aea/1, and the bytes match the Scarab artifact in ajouatom/openpilot carrot-wip. The public model card confirms the Scarab architecture but does not itself publish this ONNX SHA/checkpoint mapping; treat the artifact's provenance as pinned to the reviewed CarrotWIP copy, not as an independently re-downloaded official binary.
- Comma's reported open-loop and closed-loop metrics are model-evaluation results, not EV6/C4 road validation. The model card reports a 72.84% Scarab highway-convergence pass rate in its closed-loop simulation; this cannot be interpreted as a vehicle-specific success probability.


- Both planner processes now refresh the Scarab-ready/fallback state every 100 ms rather than every second. This bounds the interval in which the planner could continue using Scarab-specific behavior after modeld has fallen back to CD210.
- The three recurrent tensors above occupy 2,232,448 bytes (about 2.13 MiB) at their declared dtypes. This is only the recurrent-state allocation; it excludes compiled model weights, activations, camera buffers, QCOM runtime allocations, and allocator overhead, so it cannot establish total C4 RAM headroom.
- The catch-up unit test and production artifact-check script were updated to expect no published output for prepare_only frames. They have not been executed. No CI workflow is configured on this branch, and GitHub reports no workflow runs for the branch head.
