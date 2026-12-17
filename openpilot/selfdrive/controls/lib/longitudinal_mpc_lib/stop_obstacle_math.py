"""Pure stop-obstacle math shared by the MPC and host unit tests."""
from openpilot.selfdrive.carrot.traffic_stop import get_traffic_stop_obstacle_distance


def get_safe_obstacle_distance(v_ego, t_follow=1.45, comfort_brake=2.5, stop_distance=6.0):
  if comfort_brake <= 0:
    raise ValueError("comfort_brake must be positive")
  if t_follow < 0 or stop_distance < 0:
    raise ValueError("follow time and standstill distance must be non-negative")
  speed = max(0.0, float(v_ego))
  return (speed ** 2) / (2.0 * comfort_brake) + t_follow * speed + stop_distance


def get_blended_traffic_stop_obstacle_distance(stop_distance, cruise_position, v_cruise,
                                                t_follow, comfort_brake, standstill_distance,
                                                distance_adjust):
  """Keep Carrot's confirmed stop point as an MPC obstacle in blended mode."""
  cruise_obstacle = cruise_position + get_safe_obstacle_distance(
    max(0.0, v_cruise), t_follow, comfort_brake, standstill_distance,
  )
  return get_traffic_stop_obstacle_distance(stop_distance, cruise_obstacle, distance_adjust)
