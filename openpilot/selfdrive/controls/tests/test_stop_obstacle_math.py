import pytest

from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.stop_obstacle_math import (
  get_blended_traffic_stop_obstacle_distance, get_safe_obstacle_distance,
)


def test_safe_obstacle_distance_matches_following_and_braking_terms():
  assert get_safe_obstacle_distance(20.0, 1.45, 2.5, 6.0) == pytest.approx(115.0)


def test_negative_cruise_speed_is_clamped_to_standstill_distance():
  assert get_safe_obstacle_distance(-3.0, 1.45, 2.5, 6.0) == pytest.approx(6.0)


@pytest.mark.parametrize("speed, brake", [(10.0, 0.0), (10.0, -1.0)])
def test_invalid_comfort_brake_is_rejected(speed, brake):
  with pytest.raises(ValueError, match="comfort_brake"):
    get_safe_obstacle_distance(speed, 1.45, brake, 6.0)


def test_blended_mode_preserves_near_active_signal_stop():
  assert get_blended_traffic_stop_obstacle_distance(30.0, 0.0, 20.0, 1.45, 2.5, 6.0, 0.0) == pytest.approx(30.0)


def test_blended_mode_does_not_activate_inactive_stop_sentinel():
  assert get_blended_traffic_stop_obstacle_distance(1000.0, 0.0, 20.0, 1.45, 2.5, 6.0, 0.0) == pytest.approx(1000.0)


def test_blended_mode_applies_distance_adjustment():
  assert get_blended_traffic_stop_obstacle_distance(30.0, 0.0, 20.0, 1.45, 2.5, 6.0, -2.0) == pytest.approx(28.0)


def test_blended_mode_smoothly_releases_signal_stop_above_release_boundary():
  result = get_blended_traffic_stop_obstacle_distance(80.0, 0.0, 20.0, 1.45, 2.5, 6.0, 0.0)
  assert 80.0 < result < 115.0
