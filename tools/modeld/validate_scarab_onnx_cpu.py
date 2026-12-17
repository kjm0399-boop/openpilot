#!/usr/bin/env python3
"""Inspect and execute the pinned Scarab ONNX graph on a CPU host."""
import hashlib
import os
import tarfile
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "openpilot/selfdrive/modeld/models/scarab.onnx"
RUNTIME = ROOT / "openpilot/selfdrive/modeld/runtimes/tinygrad-9ae5c0bd3d41b172e156ad3298b7be17d9321afe.tar.gz"
EXPECTED_RUNTIME_SHA256 = "4d04d8cbfc219342e92b5707b057a4644dbc5da5860843e07210b20153c1fdbb"
EXPECTED_SHA256 = "586696c9557db8523c1bf47d21e6dcb6bfd7a6076eab39e550dbaa21cf80840c"
EXPECTED_INPUTS = {
  "new_img": ((2, 6, 128, 256), "tensor(uint8)"),
  "state_img_q": ((2, 5, 6, 128, 256), "tensor(uint8)"),
  "state_desire_q": ((132, 1, 8), "tensor(float)"),
  "state_feat_q": ((128, 1, 512), "tensor(float)"),
}
AUXILIARY_INPUTS = {"desire", "traffic_convention", "action_t"}
STATE_OUTPUTS = {
  "next_state_img_q": (2, 5, 6, 128, 256),
  "next_state_desire_q": (132, 1, 8),
  "next_state_feat_q": (128, 1, 512),
}


def main():
  runtime_digest = hashlib.sha256(RUNTIME.read_bytes()).hexdigest()
  if runtime_digest != EXPECTED_RUNTIME_SHA256:
    raise SystemExit(f"FAIL pinned Tinygrad runtime archive SHA-256 mismatch: {runtime_digest}")
  with tarfile.open(RUNTIME, "r:gz") as archive:
    members = archive.getmembers()
    expected_root = "tinygrad-9ae5c0bd3d41b172e156ad3298b7be17d9321afe"
    names = {member.name for member in members}
    if not members or any(Path(member.name).is_absolute() or ".." in Path(member.name).parts
                          or Path(member.name).parts[0] != expected_root for member in members):
      raise SystemExit("FAIL unsafe or unexpected Tinygrad archive member path")
    if f"{expected_root}/examples/openpilot/compile_onnx.py" not in names:
      raise SystemExit("FAIL pinned Tinygrad archive missing Scarab ONNX compiler entrypoint")
  print(f"PASS pinned Tinygrad runtime archive SHA-256 and safe layout: {runtime_digest}")

  digest = hashlib.sha256(MODEL.read_bytes()).hexdigest()
  if digest != EXPECTED_SHA256:
    raise SystemExit(f"FAIL model SHA-256 mismatch: {digest}")
  print(f"PASS pinned Scarab model SHA-256: {digest}")

  # Load the actual tracked binary, not a synthetic graph or LFS pointer.
  graph = onnx.load(str(MODEL), load_external_data=True)
  onnx.checker.check_model(graph)
  print("PASS ONNX graph checker")

  session = ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])
  inputs = {item.name: item for item in session.get_inputs()}
  outputs = {item.name: item for item in session.get_outputs()}

  expected_inputs = set(EXPECTED_INPUTS) | AUXILIARY_INPUTS
  expected_outputs = {"outputs", *STATE_OUTPUTS}
  if set(inputs) != expected_inputs or set(outputs) != expected_outputs:
    raise SystemExit(
      f"FAIL ONNX names: inputs={sorted(inputs)} expected={sorted(expected_inputs)}; "
      f"outputs={sorted(outputs)} expected={sorted(expected_outputs)}"
    )
  print(f"PASS exact ONNX input names: {sorted(inputs)}")
  print(f"PASS exact ONNX output names: {sorted(outputs)}")

  feed = {}
  for name, (expected_shape, expected_type) in EXPECTED_INPUTS.items():
    item = inputs[name]
    if item.type != expected_type or tuple(item.shape) != expected_shape:
      raise SystemExit(f"FAIL input {name}: got {item.type} {item.shape}, expected {expected_type} {expected_shape}")
    dtype = np.uint8 if expected_type == "tensor(uint8)" else np.float32
    feed[name] = np.zeros(expected_shape, dtype=dtype)

  # Auxiliary scalar/control inputs must be present and are populated from the
  # graph's own concrete shape/type metadata, not guessed from a model version.
  for name, item in inputs.items():
    if name in feed:
      continue
    if any(not isinstance(dim, int) or dim <= 0 for dim in item.shape):
      raise SystemExit(f"FAIL unsupported dynamic auxiliary input: {name} {item.shape}")
    if item.type == "tensor(float)":
      dtype = np.float32
    elif item.type == "tensor(uint8)":
      dtype = np.uint8
    elif item.type == "tensor(int64)":
      dtype = np.int64
    else:
      raise SystemExit(f"FAIL unsupported auxiliary input type: {name} {item.type}")
    feed[name] = np.zeros(tuple(item.shape), dtype=dtype)

  names = list(outputs)
  result = session.run(names, feed)
  values = dict(zip(names, result, strict=True))
  flat = values["outputs"]
  if flat.size != 2580 or flat.dtype != np.float32:
    raise SystemExit(f"FAIL flattened output: shape={flat.shape}, dtype={flat.dtype}, count={flat.size}")
  if not np.isfinite(flat).all():
    raise SystemExit("FAIL flattened output contains NaN/Inf")
  for name, shape in STATE_OUTPUTS.items():
    value = values[name]
    if tuple(value.shape) != shape or value.dtype != np.float32 and name != "next_state_img_q":
      raise SystemExit(f"FAIL recurrent output {name}: shape={value.shape}, dtype={value.dtype}")
    if not np.isfinite(value).all() and value.dtype != np.uint8:
      raise SystemExit(f"FAIL recurrent output {name} contains NaN/Inf")
  print("PASS Scarab ONNX Runtime CPU inference")
  print(f"PASS flattened output: {flat.shape}, {flat.dtype}, {flat.size} values")
  print("PASS recurrent state output shapes and finite values")
  print("NOTE: CPU ONNX validation does not prove Tinygrad/QCOM or C4 GPU compatibility.")


if __name__ == "__main__":
  main()
