# Follow-up engineering notes: planner and AGNOS updater comparison

Date: 2026-12-17
Branch: `work/ev6-scarab-agnos20-op1`
Base: `234468f26e44dfff164b49b88ff615f9fde618f1`

## Scope exclusion

Driver sleep detection / sleep warning is explicitly out of scope and must not be ported.

## Longitudinal planner comparison

Files inspected:
- Upstream v1.0: `openpilot/selfdrive/controls/lib/longitudinal_planner.py` (blob `efc68bb3585850375d74002a40570d23e6945ac7`)
- Carrot Rust branch: `openpilot/selfdrive/controls/lib/longitudinal_planner.py` (blob `0ecd9b6868a9cfe15e3d243f9c18f2d4dca5795c`)
- Carrot process wiring: `openpilot/selfdrive/controls/plannerd.py` (blob `5be03dfc75f32926628a31259c61f34b7f92284e`)
- Carrot custom MPC: `openpilot/selfdrive/controls/lib/longitudinal_mpc_lib/long_mpc.py` (blob `9a834d38a125eaade9e94841ef4a3fc9a4cd1983`)

Findings:
- Upstream planner is not a self-contained feature module. It combines MPC, cruise acceleration, end-to-end action acceleration, curve-speed adjustment, and accel boost, then publishes the selected plan.
- Carrot planner has a substantially different interface: it calls `CarrotPlanner.update()`, applies Carrot-specific acceleration limits, coast logic, cut-in pre-deceleration, lead tracking continuity, lead preview/rate limiting, gap/cutout logic inside its custom MPC, and EV6/Carrot action handling.
- Carrot's `plannerd.py` also owns both lateral and longitudinal planners in one process, with Hyundai-specific liveTracks/radar wake-up logic, fast radar overlay, stopping-lead filter, and runtime diagnostics. Replacing this with upstream plannerd would discard important behavior and alter timing/CPU scheduling.
- Therefore, do not transplant upstream `longitudinal_planner.py`, `plannerd.py`, or `long_mpc.py` wholesale. The safe port target is a narrow lead-cue interface and fusion policy, leaving Carrot's MPC, ATC/SCC, radar ownership, stop shaping, and EV6 behavior intact.

## Smart lead fusion: source-level status

- The official 1.0 release notes state that the smart lead planner fuses model cues (including brake-light and traffic-light cues) with radar.
- The official v1.0 planner file consumes the existing `modelV2` and `radarState` messages; it does not expose a clearly isolated module named `smart_lead_planner` in the inspected tree.
- The official model card describes visual lead labeling as fusion of radar measurements and segmentation detections. This is a training/data labeling description and must not be confused with proof of the exact on-device inference/runtime fusion API.
- Carrot already has an advanced independent radar implementation (`selfdrive/carrot/radar/radard_dpath.py`) and custom stationary model-lead matching in `traffic_stop.py`. These are not interchangeable with upstream model outputs.
- Before any code port, the remaining dependency trace must identify the exact v1.0 schema fields and call sites for brake-light/traffic-light evidence, future-lead probability, lead identity, and planner consumption. No speculative fields or guessed cereal schema additions should be introduced.

## AGNOS 20 updater/manifest comparison

Files inspected:
- Official v1.0 manifest: `openpilot/system/hardware/comma/agnos.json` (blob `b1465ff49ddd30dc219087ad4443bcac7d3e8a3c`)
- Official updater: `openpilot/common/hardware/comma/agnos.py` (blob `124f74efdc465fbd8d2a3a72fe4868ffb7d354e1`)
- Carrot manifest: `openpilot/system/hardware/tici/agnos.json` (blob `d158713ebf2940a32fe2dd69c96bac59dd664e19`)
- Carrot updater: `openpilot/system/hardware/tici/agnos.py` (blob `2427e217294c34893eb23ce501572b73859bf6aa`)

Verified differences:
- Official v1.0 C4 system partition is 2,147,483,648 bytes (2 GiB), sparse, A/B, with an alternate uncompressed URL/hash entry. The current Carrot 19.8 C4 system partition is 4,718,592,000 bytes (4.7 GB), sparse, A/B.
- Official manifest has current bootloader/boot/system hashes and per-partition metadata; the Carrot manifest includes custom 19.8 boot/system URLs and custom Bluetooth build provenance. These cannot be mixed.
- Official updater streams and verifies compressed and raw hashes, flashes the inactive slot, then verifies/swaps A/B. It does not contain Carrot's resumable compressed download cache, manifest-digest confirmation marker, update lock, and expanded retry/progress behavior.
- Carrot updater adds resumable cache downloads, compressed-cache checksum validation, explicit update confirmation bound to the manifest digest, lock protection, retry controls, and cache cleanup. A naive copy of the official updater would regress these safeguards.
- AGNOS 20 integration must therefore port the official manifest/image and any required OS/updater semantics while retaining Carrot's cache/confirmation/locking behavior, after checking the exact C4 partition map and rollback path. No flashing or manifest replacement has been performed.

## Current implementation status

- No sleep-warning work is planned.
- No Scarab model artifact was downloaded or added; no official signed model manifest/hash was identified in the inspected source.
- No driving logic, cereal schema, model catalog, AGNOS manifest, updater, Panda firmware, active C4 installation, or existing branch has been modified.
- This note is source analysis only; no clone/build/test environment is available through the current GitHub file interface. Do not label this as completed integration or a successful build.


## Smart lead implementation trace (additional, exact call sites)

The v1.0 smart lead behavior is more concrete than the initial search suggested. It is implemented across the model output, radar matching, and longitudinal MPC rather than in one standalone planner module.

Inspected upstream v1.0:
- `openpilot/cereal/log.capnp`: `ModelDataV2.leadsV3` contains three predicted lead tracks; each has probability, probability timestamp, trajectory time, x/y position, velocity, acceleration, and uncertainty arrays.
- `openpilot/selfdrive/modeld/fill_model_msg.py`: populates all three `leadsV3` tracks from model outputs.
- `openpilot/selfdrive/controls/radard.py`: filters the two primary lead probabilities and calls `get_lead()` to match each model lead to physical radar tracks, publishing the matched results in `radarState.leadOne/leadTwo`.
- `openpilot/selfdrive/controls/lib/longitudinal_mpc_lib/long_mpc.py`: `process_lead(model_lead, radar_lead)` starts from the physical radar lead trajectory, then when a model lead is available and the radar lead's model probability is high, fuses the model's predicted acceleration trajectory with the radar trajectory. Near hard-braking situations it smoothly falls back toward the more pessimistic trajectory. The MPC calls this for both leadOne and leadTwo.

Carrot compatibility:
- The Carrot Rust branch's `ModelDataV2` schema already contains `leadsV3` with the same field ordinals and field meanings as upstream v1.0. It also retains Carrot-only fields, so replacing the schema is unnecessary and unsafe.
- Carrot's model output fill path already writes `leadsV3`; its parser already decodes the `lead` and `lead_prob` tensors. This means the basic message transport and model-lead decoding path exists in the current branch.
- Carrot's independent `radard_dpath.py` consumes `modelV2` and its `DPathRadarController` performs its own physical radar/model matching. This path must be compared against upstream `radard.get_lead()` semantics; do not run both radar daemons or overwrite its radarState ownership.
- Critical gap: Carrot's current custom MPC `process_lead(self, lead)` only consumes the already-published radar lead fields and extrapolates the radar trajectory. It does not receive the corresponding `modelV2.leadsV3[i]` or blend the model-predicted lead acceleration trajectory. The call to `mpc.update()` currently passes `radarState`, not the model message. Thus the upstream smart lead trajectory fusion is not present in the custom MPC path even though Carrot publishes model leads.
- A narrow candidate port is to pass the current model message into Carrot MPC and add an optional model-trajectory fusion stage to `process_lead`, while retaining Carrot's radar association, cut-in policies, custom follow-distance logic, lead acceleration response, gap/cutout logic, and all existing constraints. It must be disabled by default until offline route replay establishes that model lead ordering/identity matches radar leadOne/leadTwo and that model probability gating is calibrated.
- The official upstream code also relies on `radarState.leadOne.modelProb` and the radar match identity; Carrot's radarState producer and lead field population must be validated before reusing those thresholds.

This is a much better-defined first software port than replacing the planner. It still requires a real repository checkout, code editing, unit/replay tests, and build; no source changes to the driving stack were made in this source-only inspection.
