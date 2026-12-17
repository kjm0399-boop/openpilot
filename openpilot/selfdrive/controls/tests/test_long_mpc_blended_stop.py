import pytest

from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.stop_obstacle_math import (
  get_blended_traffic_stop_obstacle_distance,
)


def test_blended_mode_keeps_active_carrot_stop_endpoint_as_mpc_obstacle():
  obstacle = get_blended_traffic_stop_obstacle_distance(
    stop_distance=30.0,
    cruise_position=0.0,
    v_cruise=20.0,
    t_follow=1.45,
    comfort_brake=2.5,
    standstill_distance=6.0,
    distance_adjust=0.0,
  )

  assert obstacle == pytest.approx(30.0)
  assert obstacle < 50.0


def test_blended_mode_inactive_stop_sentinel_does_not_constrain_cruise():
  obstacle = get_blended_traffic_stop_obstacle_distance(
    stop_distance=1000.0,
    cruise_position=0.0,
    v_cruise=20.0,
    t_follow=1.45,
    comfort_brake=2.5,
    standstill_distance=6.0,
    distance_adjust=0.0,
  )

  # 20 m/s cruise safe distance: 20²/(2*2.5) + 1.45*20 + 6 = 115 m.
  assert obstacle == pytest.approx(1000.0)
  assert obstacle > 115.0
