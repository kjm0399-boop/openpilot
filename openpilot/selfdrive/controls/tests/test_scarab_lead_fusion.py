"""Focused tests for the production lead-fusion method without native MPC codegen."""
import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np


def load_production_lead_methods():
  source_path = Path(__file__).resolve().parents[1] / "lib/longitudinal_mpc_lib/long_mpc.py"
  tree = ast.parse(source_path.read_text(), filename=str(source_path))
  mpc = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LongitudinalMpc")
  methods = [node for node in mpc.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
             and node.name in ("integrate_lead", "process_lead")]
  if {node.name for node in methods} != {"integrate_lead", "process_lead"}:
    raise AssertionError("production LongitudinalMpc lead methods not found")

  times = np.linspace(0.0, 10.0, 13)
  namespace = {
    "np": np,
    "T_IDXS": times,
    "T_DIFFS": np.diff(times, prepend=[0.0]),
    "LEAD_ACCEL_TAU": 1.5,
    "MIN_X_LEAD_FACTOR": 0.5,
    "ACCEL_MIN": -4.0,
    "CLIP_MODEL_LEAD_ACCEL": 2.0,
    "RADAR_RESIDUAL_W": np.exp(-times / 2.0),
    "STOP_DISTANCE": 6.0,
    "LEAD_FALLBACK_RANGE": [2.5, 3.5],
    "ModelConstants": SimpleNamespace(LEAD_T_IDXS=np.linspace(0.0, 10.0, 6)),
    "get_stopped_equivalence_factor": lambda speed, brake=2.5: speed ** 2 / (2.0 * brake),
  }
  test_class = ast.ClassDef(name="LeadFusionHarness", bases=[], keywords=[], body=methods, decorator_list=[])
  module = ast.fix_missing_locations(ast.Module(body=[test_class], type_ignores=[]))
  exec(compile(module, str(source_path), "exec"), namespace)
  return namespace["LeadFusionHarness"]


LeadFusionHarness = load_production_lead_methods()


def make_mpc():
  mpc = LeadFusionHarness()
  mpc.x0 = np.array([0.0, 20.0, 0.0])
  return mpc


def make_radar_lead(model_prob=0.9, distance=60.0, speed=18.0, accel=-1.0, radar=True):
  return SimpleNamespace(status=True, radar=radar, dRel=distance, vLead=speed, aLeadK=accel,
                         aLeadTau=1.0, modelProb=model_prob)


def test_model_acceleration_is_fused_only_for_confident_radar_match():
  mpc = make_mpc()
  radar = make_radar_lead(model_prob=0.9)
  model = SimpleNamespace(a=[-3.0, -3.0, -3.0, -3.0, -3.0, -3.0])

  fused, _ = mpc.process_lead(radar, model)
  radar_only, _ = mpc.process_lead(radar, None)

  assert np.isfinite(fused).all()
  assert not np.allclose(fused, radar_only)


def test_low_model_probability_keeps_radar_only_trajectory():
  mpc = make_mpc()
  radar = make_radar_lead(model_prob=0.2)
  model = SimpleNamespace(a=[-4.0, -4.0, -4.0, -4.0, -4.0, -4.0])

  fused, _ = mpc.process_lead(radar, model)
  radar_only, _ = mpc.process_lead(radar, None)

  np.testing.assert_allclose(fused, radar_only)


def test_vision_only_primary_does_not_use_radar_fusion():
  mpc = make_mpc()
  vision_only = make_radar_lead(model_prob=0.9, radar=False)
  model = SimpleNamespace(a=[-4.0, -4.0, -4.0, -4.0, -4.0, -4.0])

  fused, _ = mpc.process_lead(vision_only, model)
  radar_only, _ = mpc.process_lead(vision_only, None)

  np.testing.assert_allclose(fused, radar_only)


def test_missing_radar_lead_does_not_fuse_a_vision_prediction():
  mpc = make_mpc()
  model = SimpleNamespace(a=[-5.0, -5.0, -5.0, -5.0, -5.0, -5.0])

  fused, _ = mpc.process_lead(None, model)
  radar_only, _ = mpc.process_lead(None, None)

  np.testing.assert_allclose(fused, radar_only)


def test_scarab_blended_mpc_keeps_carrot_signal_stop_obstacle():
  from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.stop_obstacle_math import (
    get_blended_traffic_stop_obstacle_distance,
  )

  obstacle = get_blended_traffic_stop_obstacle_distance(
    stop_distance=35.0,
    cruise_position=0.0,
    v_cruise=25.0,
    t_follow=1.5,
    comfort_brake=2.4,
    standstill_distance=6.0,
    distance_adjust=2.5,
  )
  assert 35.0 < obstacle < 200.0


def test_scarab_blended_mpc_leaves_inactive_carrot_stop_unconstraining():
  from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.stop_obstacle_math import (
    get_blended_traffic_stop_obstacle_distance,
  )

  obstacle = get_blended_traffic_stop_obstacle_distance(
    stop_distance=1000.0,
    cruise_position=0.0,
    v_cruise=25.0,
    t_follow=1.5,
    comfort_brake=2.4,
    standstill_distance=6.0,
    distance_adjust=2.5,
  )
  assert obstacle > 1000.0
