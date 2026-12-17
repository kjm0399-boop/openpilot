import sys
from types import ModuleType, SimpleNamespace

import numpy as np

# These tests exercise the pure lead-trajectory method, not CasADi codegen or
# the compiled Acados solver. Keep those unrelated native dependencies out of
# the host-only test while importing the production LongitudinalMpc method.
interfaces = ModuleType("opendbc.car.interfaces")
interfaces.ACCEL_MIN = -4.0
sys.modules.setdefault("opendbc.car.interfaces", interfaces)
casadi = ModuleType("casadi")
casadi.SX = object
casadi.vertcat = lambda *args: None
sys.modules.setdefault("casadi", casadi)
solver = ModuleType("openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.c_generated_code.acados_ocp_solver_pyx")
solver.AcadosOcpSolverCython = object
sys.modules.setdefault(solver.__name__, solver)

from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import (
  LongitudinalMpc,
  get_blended_traffic_stop_obstacle_distance,
)


def make_mpc():
  mpc = object.__new__(LongitudinalMpc)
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



def test_scarab_blended_mpc_keeps_carrot_signal_stop_obstacle():
  obstacle = get_blended_traffic_stop_obstacle_distance(
    stop_distance=35.0,
    cruise_position=0.0,
    v_cruise=25.0,
    t_follow=1.5,
    comfort_brake=2.4,
    standstill_distance=6.0,
    distance_adjust=2.5,
  )
  # A confirmed stop point must constrain the model trajectory before the
  # cruise-safe obstacle; it must not be replaced with the 1000 m sentinel.
  assert 35.0 < obstacle < 200.0


def test_scarab_blended_mpc_leaves_inactive_carrot_stop_unconstraining():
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
