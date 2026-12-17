import numpy as np
from openpilot.cereal import log
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL

PLAN_GATE = [-0.5, 1.0]


def get_accel_boost(personality=log.LongitudinalPersonality.standard):
  if personality in (log.LongitudinalPersonality.moreRelaxed, log.LongitudinalPersonality.relaxed):
    return 0.0, 0.0
  elif personality == log.LongitudinalPersonality.standard:
    return 0.15, 0.1
  elif personality == log.LongitudinalPersonality.aggressive:
    return 0.3, 0.2
  raise NotImplementedError("Longitudinal personality not supported")


class AccelBoost:
  def __init__(self, dt=DT_MDL):
    self.plan_ahead_filter = FirstOrderFilter(0.0, 0.3, dt, initialized=False)
    self.bias_filter = FirstOrderFilter(0.0, 1.0, dt)

  def reset(self):
    self.plan_ahead_filter.initialized = False
    self.bias_filter.x = 0.0

  def update(self, sm, output_a_target_e2e, curve_offset):
    bias, gain = get_accel_boost(sm['selfdriveState'].personality)
    pos = sm['modelV2'].position
    plan_ahead = pos.x[-1] / pos.t[-1] - max(sm['carState'].vEgo, 1.0) if len(pos.x) and pos.t[-1] > 0 else PLAN_GATE[0]
    self.plan_ahead_filter.update(plan_ahead)
    gate = np.interp(self.plan_ahead_filter.x, PLAN_GATE, [0.0, 1.0]) if curve_offset == 0.0 else 0.0
    self.bias_filter.x = min(self.bias_filter.x, bias * gate)
    self.bias_filter.update(bias * gate)
    gas_boost = gate * gain * max(output_a_target_e2e, 0.0)
    return output_a_target_e2e + gas_boost + self.bias_filter.x
