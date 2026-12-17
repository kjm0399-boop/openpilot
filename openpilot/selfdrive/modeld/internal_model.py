"""Prepare optional Scarab once per boot; retain CD210 as a safe startup fallback."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

from openpilot.selfdrive.modeld import cheddar_runtime as runtime
from openpilot.selfdrive.modeld import internal_model_selection as selection

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / 'models/scarab.onnx'
ARTIFACT = ROOT / 'models/scarab_tinygrad.pkl'
CAMERA_RESOLUTIONS = ((1928, 1208), (1344, 760))
# Bump only when the compiled graph/warp format or compile invocation changes.
COMPILE_CONTRACT_VERSION = 'scarab-c4-compile-v1'


def compile_identity(device):
  """Hash only inputs that change the compiled model, not ordinary worker code.

  The ONNX digest is checked on every boot so a replaced model can never be
  silently paired with a stale compiled artifact. Runtime/adapter/worker source
  changes do not force a 10-minute model recompilation; bump the explicit
  contract version if their changes alter the serialized compiled graph.
  """
  with MODEL.open('rb') as stream:
    model_sha256 = hashlib.file_digest(stream, 'sha256').hexdigest()
  if model_sha256 != runtime.MODEL_SHA256:
    raise ValueError(f'unexpected Scarab ONNX SHA-256: {model_sha256}')

  identity = hashlib.sha256()
  identity.update('\0'.join((COMPILE_CONTRACT_VERSION, device, runtime.REVISION,
                              runtime.ARCHIVE_SHA256, runtime.MODEL_SHA256,
                              *(f'{width}x{height}' for width, height in CAMERA_RESOLUTIONS))).encode())
  # The compiler/runtime revision and serialization contract are explicitly
  # pinned above. Bump COMPILE_CONTRACT_VERSION when compile_bundle(),
  # persistent-bundle serialization, or warp compilation semantics change.
  # Only the camera's concrete NV12 layout is source-hashed here; routine
  # inference-worker/adapter edits must not invalidate a costly compiled model.
  nv12_source = ROOT.parents[1] / 'system/camerad/cameras/nv12_info.py'
  identity.update(nv12_source.read_bytes())
  return identity.hexdigest()


def prepare(*, explicit=False):
  state = selection.status()
  if state.get('state') == 'deferred':
    # An earlier onroad start safely used CD210 because the first-use compile
    # was not allowed to block modeld. An explicit offroad invocation can retry.
    if selection.Params().get_bool('IsOnroad'):
      return
    if selection.retry_deferred() != 'scarab':
      return
  elif selection.freeze() != 'scarab':
    return
  if selection.status().get('failed'):
    return
  try:
    from openpilot.selfdrive.modeld.helpers import get_tg_input_devices
    device = get_tg_input_devices('openpilot.selfdrive.modeld.modeld', False)['WARP_DEV']
    if device == 'CPU' and sys.platform != 'darwin':
      device = 'CPU:LLVM'
    identity = compile_identity(device)
    marker = ARTIFACT.with_suffix('.stamp')
    if ARTIFACT.is_file() and marker.is_file() and marker.read_text() == identity:
      return
    # Never compile synchronously inside modeld startup, even while parked:
    # that blocks modeld and can make every first-use boot appear hung. Normal
    # startup always uses CD210 when the cache is missing. Only the explicit
    # offroad command (python internal_model.py) may perform the one-time compile.
    if not explicit:
      selection.defer_until_offroad()
      print('Scarab artifact missing; normal startup stays on CD210; run internal_model.py while parked to prepare it', flush=True)
      return
    if selection.Params().get_bool('IsOnroad'):
      selection.defer_until_offroad()
      print('Scarab compile refused while onroad; use CD210 for this ignition', flush=True)
      return
    runtime.ensure_runtime(ARTIFACT.parent / '.cheddar-runtime')
    env = os.environ | {'DEV': device, 'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1'}
    if device == 'QCOM':
      env.update(IMAGE='1', FLOAT16='1', NOLOCALS='1', JIT_BATCH_SIZE='0', OPENPILOT_HACKS='1')
    with tempfile.TemporaryDirectory(dir=ARTIFACT.parent, prefix='.scarab-') as directory:
      output = Path(directory) / ARTIFACT.name
      subprocess.run([sys.executable, runtime.__file__, '--onnx', str(MODEL),
                      '--output', str(output), '--camera-resolutions',
                      *(f'{width}x{height}' for width, height in CAMERA_RESOLUTIONS)],
                     env=env, check=True, timeout=600)
      output.replace(ARTIFACT)
      marker.write_text(identity)
  except Exception:
    traceback.print_exc()
    selection.internal_failed()


def load(width, height, default):
  if selection.internal_id() == 'scarab':
    try:
      from openpilot.selfdrive.modeld.cheddar_model import CheddarModelState
      model = CheddarModelState(width, height, ARTIFACT)
      # Enable Scarab-specific planner behavior only after its worker has
      # started, validated the checkpoint/output contract, and warmed up.
      selection.mark_ready()
      return model
    except Exception:
      traceback.print_exc()
      selection.internal_failed()
      # Keep the compiled cache after a runtime startup failure. A transient or
      # deterministic worker error must not trigger another 10-minute compile
      # on every ignition. Cache invalidation is an explicit offroad recovery.
      print('Scarab worker failed; retaining compiled cache and using CD210 for this boot', flush=True)
  return default(width, height, False)


if __name__ == '__main__':
  prepare(explicit=True)
