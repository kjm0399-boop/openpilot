#!/usr/bin/env python3
"""Static host validation for the isolated EV6 Scarab test branch.

This deliberately does not import the vehicle runtime, compile ARM binaries,
load model weights, or claim device acceptance.
"""
import ast
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]

PYTHON_FILES = (
  "openpilot/selfdrive/modeld/cheddar_worker.py",
  "openpilot/selfdrive/modeld/cheddar_model.py",
  "openpilot/selfdrive/modeld/cheddar_adapter.py",
  "openpilot/selfdrive/modeld/helpers.py",
  "openpilot/selfdrive/modeld/big_model.py",
  "openpilot/selfdrive/modeld/big_model_status.py",
  "openpilot/selfdrive/modeld/tests/test_cheddar_model.py",
  "openpilot/selfdrive/modeld/cheddar_model.py",
  "openpilot/selfdrive/modeld/parse_model_outputs.py",
  "openpilot/selfdrive/modeld/internal_model_selection.py",
  "openpilot/selfdrive/modeld/modeld.py",
  "openpilot/selfdrive/controls/lib/longitudinal_mpc_lib/long_mpc.py",
  "openpilot/selfdrive/controls/lib/longitudinal_mpc_lib/stop_obstacle_math.py",
  "openpilot/selfdrive/controls/tests/test_stop_obstacle_math.py",
  "openpilot/selfdrive/controls/tests/test_scarab_lead_fusion.py",
  "openpilot/selfdrive/modeld/tests/test_scarab_io_contract.py",
  "openpilot/selfdrive/controls/lib/longitudinal_planner.py",
  "openpilot/selfdrive/controls/tests/test_long_mpc_blended_stop.py",
)

SHELL_FILES = (
  "rust/tools/device_build.sh",
  "rust/tools/device_cleanup.sh",
)


def check_python(path):
  source = (ROOT / path).read_text()
  ast.parse(source, filename=path)
  return source


def require(source, tokens, label):
  missing = [token for token in tokens if token not in source]
  if missing:
    raise AssertionError(f"{label}: missing expected source contract: {missing}")


def main():
  for path in PYTHON_FILES:
    check_python(path)
    print(f"PASS Python syntax: {path}")

  for path in SHELL_FILES:
    subprocess.run(["bash", "-n", path], cwd=ROOT, check=True)
    print(f"PASS shell syntax: {path}")

  worker = (ROOT / "openpilot/selfdrive/modeld/cheddar_worker.py").read_text()
  require(worker, ("validate_compiled_output(result, adapter.count)",
                  "parser.parse_outputs", "for _ in range(3)"),
          "Scarab warmup/parser gate")

  selection = check_python("openpilot/selfdrive/modeld/internal_model_selection.py")
  require(selection, ("def requested_id", "def internal_failed",
                      "effective='cd210'", "def defer_until_offroad"),
          "CD210 fallback and offroad defer")

  modeld = (ROOT / "openpilot/selfdrive/modeld/modeld.py").read_text()
  require(modeld, ("openpilot_stop_semantics", "if 'action' not in model_output",
                  "get_accel_from_plan", "should_stop = v_ego < 0.3 and desired_accel < 0.1"),
          "OpenPilot 1.0 plan-derived action and stop semantics")

  mpc = (ROOT / "openpilot/selfdrive/controls/lib/longitudinal_mpc_lib/stop_obstacle_math.py").read_text()
  require(mpc, ("def get_blended_traffic_stop_obstacle_distance",
                "get_traffic_stop_obstacle_distance(stop_distance, cruise_obstacle, distance_adjust)"),
          "Blended MPC stop obstacle")

  build = (ROOT / "rust/tools/device_build.sh").read_text()
  require(build, ("device-built", "native_inputs_changed",
                  "Native build inputs unchanged; reusing installed Rust binaries",
                  "Build skipped in", "*.S", "*.s", "*.asm", "*.ld", "*.inc",
                  "rust/ci/runtime/*", "-s \"rust/bin/$binary\"",
                  "Built binary is missing, non-executable, or empty"),
          "Device build cache gate and non-empty native binaries")

  test = (ROOT / "openpilot/selfdrive/controls/tests/test_long_mpc_blended_stop.py").read_text()
  require(test, ("test_blended_mode_keeps_active_carrot_stop_endpoint_as_mpc_obstacle",
                 "test_blended_mode_inactive_stop_sentinel_does_not_constrain_cruise"),
          "Blended stop regression test presence")
  require((ROOT / "openpilot/selfdrive/controls/tests/test_stop_obstacle_math.py").read_text(),
          ("test_safe_obstacle_distance_matches_following_and_braking_terms",
           "test_blended_mode_smoothly_releases_signal_stop_above_release_boundary"),
          "MPC stop math unit tests")
  require((ROOT / "openpilot/selfdrive/controls/tests/test_scarab_lead_fusion.py").read_text(),
          ("test_model_acceleration_is_fused_only_for_confident_radar_match",
           "test_low_model_probability_keeps_radar_only_trajectory",
           "test_vision_only_primary_does_not_use_radar_fusion"),
          "Scarab model/radar lead fusion regression tests")
  require((ROOT / "openpilot/selfdrive/modeld/tests/test_scarab_io_contract.py").read_text(),
          ("test_scarab_output_names_and_tensor_shapes_match_modelv2_parser",
           "test_scarab_bundle_contract_rejects_wrong_recurrent_state_shape"),
          "Scarab I/O contract unit tests")

  subprocess.run([sys.executable, str(ROOT / "tools/ci/test_device_build_cache.py")], cwd=ROOT, check=True)
  print("PASS Scarab/CD210/MPC/build-cache source contracts")
  print("NOTE: static checks only; no ONNX inference, pytest runtime, ARM build, C4 boot, or vehicle test was run.")


if __name__ == "__main__":
  main()
