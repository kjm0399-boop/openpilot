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
ARTIFACT = ROOT / 'models/scarab_tinygrad.pkl'


def prepare():
  if selection.freeze() != 'scarab':
    return
  if selection.status().get('failed'):
    return
  try:
    from openpilot.selfdrive.modeld.helpers import get_tg_input_devices
    device = get_tg_input_devices('openpilot.selfdrive.modeld.modeld', False)['WARP_DEV']
    if device == 'CPU' and sys.platform != 'darwin':
      device = 'CPU:LLVM'
    identity = hashlib.sha256(device.encode())
    for source in (Path(__file__), Path(runtime.__file__), ROOT / 'precompiled_artifact.py',
                   ROOT / 'generic_model_runtime.py', ROOT / 'cheddar_adapter.py',
                   ROOT / 'cheddar_model.py', ROOT / 'cheddar_worker.py',
                   ROOT / 'internal_model_selection.py',
                   ROOT.parents[1] / 'system/camerad/cameras/nv12_info.py'):
      identity.update(source.read_bytes())
    runtime.ensure_runtime(ARTIFACT.parent / '.cheddar-runtime')
    marker = ARTIFACT.with_suffix('.stamp')
    if ARTIFACT.is_file() and marker.is_file() and marker.read_text() == identity.hexdigest():
      selection.mark_ready()
      return
    env = os.environ | {'DEV': device, 'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1'}
    if device == 'QCOM':
      env.update(IMAGE='1', FLOAT16='1', NOLOCALS='1', JIT_BATCH_SIZE='0', OPENPILOT_HACKS='1')
    with tempfile.TemporaryDirectory(dir=ARTIFACT.parent, prefix='.scarab-') as directory:
      output = Path(directory) / ARTIFACT.name
      subprocess.run([sys.executable, runtime.__file__, '--onnx', str(ROOT / 'models/scarab.onnx'),
                      '--output', str(output), '--camera-resolutions', '1928x1208', '1344x760'],
                     env=env, check=True, timeout=600)
      output.replace(ARTIFACT)
      marker.write_text(identity.hexdigest())
    selection.mark_ready()
  except Exception:
    traceback.print_exc()
    selection.internal_failed()


def load(width, height, default):
  if selection.internal_id() == 'scarab':
    try:
      from openpilot.selfdrive.modeld.cheddar_model import CheddarModelState
      return CheddarModelState(width, height, ARTIFACT)
    except Exception:
      traceback.print_exc()
      selection.internal_failed()
      try:
        ARTIFACT.with_suffix('.stamp').unlink(missing_ok=True)
      except OSError:
        traceback.print_exc()
  return default(width, height, False)


if __name__ == '__main__':
  prepare()
