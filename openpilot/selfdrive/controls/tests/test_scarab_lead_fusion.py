from types import SimpleNamespace

import numpy as np

from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalMpc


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
