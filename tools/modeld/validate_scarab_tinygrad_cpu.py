#!/usr/bin/env python3
"""Compile the pinned Scarab graph with its pinned Tinygrad runtime on CPU."""
import hashlib
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "openpilot/selfdrive/modeld/models/scarab.onnx"
RUNTIME_ARCHIVE = ROOT / "openpilot/selfdrive/modeld/runtimes/tinygrad-9ae5c0bd3d41b172e156ad3298b7be17d9321afe.tar.gz"
EXPECTED_MODEL_SHA256 = "586696c9557db8523c1bf47d21e6dcb6bfd7a6076eab39e550dbaa21cf80840c"
EXPECTED_RUNTIME_SHA256 = "4d04d8cbfc219342e92b5707b057a4644dbc5da5860843e07210b20153c1fdbb"
CAMERAS = ((1928, 1208), (1344, 760))
STATE_SHAPES = {
  "state_img_q": (2, 5, 6, 128, 256),
  "state_desire_q": (132, 1, 8),
  "state_feat_q": (128, 1, 512),
}


def read_worker_line(process, timeout, log_path):
  with selectors.DefaultSelector() as selector:
    selector.register(process.stdout, selectors.EVENT_READ)
    deadline = time.monotonic() + timeout
    data = bytearray()
    while time.monotonic() < deadline:
      if not selector.select(max(0, deadline - time.monotonic())):
        continue
      chunk = os.read(process.stdout.fileno(), 4096)
      if not chunk:
        detail = log_path.read_text(errors="replace")[-6000:]
        raise RuntimeError(f"Scarab worker exited ({process.poll()}): {detail}")
      data.extend(chunk)
      if b"\n" in data:
        line, remainder = data.split(b"\n", 1)
        if remainder:
          raise RuntimeError(f"unexpected extra worker protocol bytes: {remainder!r}")
        return bytes(line + b"\n")
  detail = log_path.read_text(errors="replace")[-6000:]
  raise TimeoutError(f"Scarab worker protocol timed out: {detail}")


def check_production_worker(artifact, directory, width, height):
  worker = ROOT / "openpilot/selfdrive/modeld/cheddar_worker.py"
  shared_path = directory / f"worker-{width}x{height}.shared"
  log_path = directory / f"worker-{width}x{height}.log"
  shared_path.touch()
  env = os.environ | {
    "DEV": "CPU", "IMAGE": "1", "FLOAT16": "1", "NOLOCALS": "1",
    "JIT_BATCH_SIZE": "0", "OPENPILOT_HACKS": "1", "PYTHONPATH": str(ROOT),
  }
  with log_path.open("wb") as log:
    process = subprocess.Popen([sys.executable, str(worker), str(artifact), str(shared_path), str(width), str(height)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, bufsize=0, env=env)
    try:
      info = json.loads(read_worker_line(process, 180, log_path))
      if info.get("checkpoint") != "22843c35-4236-4971-bc3b-934fb0cddfc2/40960/b387361f-2abe-4fd3-b341-2f920dcd4aea/1":
        raise SystemExit("FAIL production worker checkpoint handshake")
      if info.get("output_count") != 2580 or info.get("frame_size", 0) <= 0:
        raise SystemExit(f"FAIL production worker shared-memory contract: {info}")
      required = {"pose", "wide_from_device_euler", "road_transform", "lane_lines",
                  "road_edges", "lane_lines_prob", "desire_pred", "meta", "lead_prob",
                  "lead", "plan", "desire_state", "action"}
      if not required.issubset(info.get("output_slices", {})):
        raise SystemExit("FAIL production worker parser output slices")
      action_slice = info["output_slices"].get("action")
      if action_slice is None or action_slice[1] - action_slice[0] != 2:
        raise SystemExit("FAIL production worker action output slice")
      for command, expected in ((b"r", b"1\n"), (b"z", b"Z\n"), (b"r", b"1\n")):
        process.stdin.write(command)
        process.stdin.flush()
        reply = read_worker_line(process, 60, log_path)
        if reply != expected:
          raise RuntimeError(f"invalid Scarab worker response: {reply!r}, expected {expected!r}")
      process.stdin.close()
      if process.wait(timeout=15) != 0:
        raise RuntimeError(f"Scarab worker exited with {process.returncode}")
    finally:
      if process.poll() is None:
        process.kill()
        process.wait(timeout=5)
      process.stdout.close()
      if process.stdin and not process.stdin.closed:
        process.stdin.close()
  shared_path.unlink(missing_ok=True)
  print(f"PASS production Scarab worker {width}x{height}: startup warmup, shared-memory handshake, inference, reset and restart inference", flush=True)


def main():
  model_sha = hashlib.sha256(MODEL.read_bytes()).hexdigest()
  runtime_sha = hashlib.sha256(RUNTIME_ARCHIVE.read_bytes()).hexdigest()
  if model_sha != EXPECTED_MODEL_SHA256:
    raise SystemExit(f"FAIL Scarab model hash: {model_sha}")
  if runtime_sha != EXPECTED_RUNTIME_SHA256:
    raise SystemExit(f"FAIL Tinygrad runtime hash: {runtime_sha}")
  if os.environ.get("DEV") not in ("CPU", "CPU:LLVM"):
    raise SystemExit("FAIL Tinygrad CPU validation must explicitly select DEV=CPU or CPU:LLVM")
  print(f"PASS pinned model/runtime hashes: {model_sha} / {runtime_sha}", flush=True)

  # Import only after selecting the isolated pinned runtime and CPU backend.
  from openpilot.selfdrive.modeld.cheddar_runtime import compile_bundle, load_bundle

  with tempfile.TemporaryDirectory(prefix="scarab-tinygrad-cpu-") as temp_dir:
    artifact = Path(temp_dir) / "scarab_tinygrad.pkl"
    compile_bundle(MODEL, artifact, CAMERAS)
    from tinygrad import Tensor, Device
    if not artifact.is_file() or artifact.stat().st_size <= 0:
      raise SystemExit("FAIL Tinygrad compiler did not produce an artifact")
    print(f"PASS Tinygrad model and both NV12 warp graphs compiled: {artifact.stat().st_size} bytes", flush=True)

    bundle = load_bundle(artifact)
    if bundle.get("model_sha256") != EXPECTED_MODEL_SHA256:
      raise SystemExit("FAIL serialized artifact model identity")
    if bundle.get("runtime_revision") != "9ae5c0bd3d41b172e156ad3298b7be17d9321afe":
      raise SystemExit("FAIL serialized artifact runtime identity")
    if set(bundle.get("warps", {})) != set(CAMERAS):
      raise SystemExit(f"FAIL serialized warp resolutions: {set(bundle.get('warps', {}))}")
    specs, output_specs = bundle["input_specs"], bundle["output_specs"]
    for name, shape in STATE_SHAPES.items():
      if name not in specs or tuple(specs[name][0]) != shape:
        raise SystemExit(f"FAIL compiled recurrent input contract: {name}")
      next_name = f"next_{name}"
      if next_name not in output_specs or tuple(output_specs[next_name][0]) != shape:
        raise SystemExit(f"FAIL compiled recurrent output contract: {next_name}")
    if tuple(output_specs["outputs"][0]) != (1, 2580):
      raise SystemExit(f"FAIL compiled flattened output shape: {output_specs['outputs'][0]}")
    print("PASS serialized artifact round-trip, checkpoint, state aliases and output contract", flush=True)

    inputs = {
      name: Tensor(np.zeros(shape, dtype=np.dtype(dtype)), device=device).realize()
      for name, (shape, dtype, device) in specs.items()
    }
    outputs = {
      name: Tensor(np.zeros(shape, dtype=np.dtype(dtype)), device=device).realize()
      for name, (shape, dtype, device) in output_specs.items()
    }
    bundle["run"](output_buffers=outputs, **inputs)
    flat = outputs["outputs"].numpy()
    if flat.shape != (1, 2580) or flat.dtype != np.float32 or not np.isfinite(flat).all():
      raise SystemExit(f"FAIL Tinygrad compiled inference output: {flat.shape} {flat.dtype}")
    for name, shape in STATE_SHAPES.items():
      value = outputs[f"next_{name}"].numpy()
      if value.shape != shape or not np.isfinite(value).all():
        raise SystemExit(f"FAIL Tinygrad recurrent output: {name} {value.shape}")

    # Match the worker startup gate: parse real compiled-model outputs three
    # times before treating the Scarab worker as ready. This exercises the
    # complete ModelV2 parser contract, not only the flattened tensor length.
    from openpilot.selfdrive.modeld.cheddar_adapter import validate_scarab_bundle_contract
    from openpilot.selfdrive.modeld.parse_model_outputs import Parser
    _, _, output_slices, _, _ = validate_scarab_bundle_contract(bundle)
    parser_inputs = {name: flat[:, section].copy()
                     for name, section in output_slices.items()}
    for _ in range(3):
      parsed = Parser().parse_outputs({name: value.copy() for name, value in parser_inputs.items()})
      required = {"pose", "wide_from_device_euler", "road_transform", "lane_lines",
                  "road_edges", "lane_lines_prob", "desire_pred", "meta", "lead_prob",
                  "lead", "plan", "desire_state"}
      if not required.issubset(parsed):
        raise SystemExit(f"FAIL ModelV2 parser outputs missing: {required - set(parsed)}")
      if any(not np.isfinite(value).all() for value in parsed.values()):
        raise SystemExit("FAIL ModelV2 parser produced non-finite output")
      if parsed["action"].shape != (1, 2):
        raise SystemExit(f"FAIL Scarab action output shape: {parsed['action'].shape}")

    # Exercise the production CheddarAdapter, its two compiled NV12 warps,
    # shared-buffer transfer binding, recurrent state aliases, and parser gate.
    from openpilot.selfdrive.modeld.cheddar_adapter import CheddarAdapter
    adapter = CheddarAdapter(bundle, *CAMERAS[0])
    adapter.views["tfm"][:] = np.eye(3, dtype=np.float32)
    adapter.views["big_tfm"][:] = np.eye(3, dtype=np.float32)
    adapter.bind_shared(adapter.packed)
    adapter_parser = Parser()
    for _ in range(3):
      result = adapter.run()
      if result.shape != (2580,) or result.dtype != np.float32 or not np.isfinite(result).all():
        raise SystemExit(f"FAIL CheddarAdapter inference output: {result.shape} {result.dtype}")
      parsed = adapter_parser.parse_outputs({name: result[np.newaxis, section].copy()
                                             for name, section in adapter.output_slices.items()})
      if any(not np.isfinite(value).all() for value in parsed.values()):
        raise SystemExit("FAIL CheddarAdapter parser produced non-finite output")
      if parsed["action"].shape != (1, 2):
        raise SystemExit(f"FAIL CheddarAdapter action output shape: {parsed['action'].shape}")
    Device[Device.DEFAULT].synchronize()
    print("PASS production CheddarAdapter transfer binding, both NV12 warps and three warmup inferences", flush=True)
    for width, height in CAMERAS:
      check_production_worker(artifact, Path(temp_dir), width, height)

    helper_env = os.environ | {"DEV": "CPU", "PYTHONPATH": str(ROOT)}
    subprocess.run([sys.executable, str(ROOT / "tools/modeld/check_cheddar_aliases.py"), str(artifact)],
                   check=True, env=helper_env, timeout=600)
    subprocess.run([sys.executable, str(ROOT / "tools/modeld/check_cheddar_runtime.py"),
                    "--directory", str(Path(temp_dir) / "runtime-contract")],
                   check=True, env=helper_env, timeout=300)
    print("PASS pinned Tinygrad CPU compiled inference", flush=True)
    print("PASS recurrent-state output shapes and finite values", flush=True)
    print("PASS three full ModelV2 parser warmup passes", flush=True)
    print("NOTE: CPU compile/inference validates Tinygrad graph serialization and execution, not QCOM GPU kernel compatibility.", flush=True)


if __name__ == "__main__":
  main()
