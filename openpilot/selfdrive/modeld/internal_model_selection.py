"""Boot-frozen selector for the internal C4 driving model."""
import json
from pathlib import Path

def Params():
  # Keep selector state-machine tests runnable without the compiled params_pyx extension.
  from openpilot.common.params import Params as ParamsImpl
  return ParamsImpl()


def boot_id():
  try:
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()
  except OSError:
    return 'desktop'


def _read(params):
  value = params.get('InternalDrivingModelStatus')
  if isinstance(value, bytes):
    value = value.decode('utf-8', errors='replace')
  try:
    parsed = json.loads(value) if value else {}
    return parsed if isinstance(parsed, dict) else {}
  except (TypeError, ValueError):
    return {}


def _write(params, value):
  params.put('InternalDrivingModelStatus', json.dumps(value, separators=(',', ':')))


def requested_id(params=None):
  params = params or Params()
  try:
    return 'scarab' if params.get_int('InternalDrivingModel') == 1 else 'cd210'
  except Exception:
    return 'cd210'


def freeze():
  params = Params()
  current_boot = boot_id()
  state = _read(params)
  if state.get('boot') == current_boot and state.get('effective') in ('cd210', 'scarab'):
    return state['effective']
  requested = requested_id(params)
  _write(params, {'boot': current_boot, 'requested': requested, 'effective': requested,
                  'state': 'selected', 'failed': False})
  return requested


def status():
  params = Params()
  state = _read(params)
  return state if state.get('boot') == boot_id() else {}


def internal_id():
  state = status()
  if state.get('effective') in ('cd210', 'scarab'):
    return state['effective']
  # Freeze the requested model on first access so planner and modeld cannot
  # observe different selections during the same ignition cycle.
  return freeze()


def is_ready():
  state = status()
  return state.get('effective') == 'scarab' and state.get('state') == 'ready' and not state.get('failed', False)


def mark_ready():
  params = Params()
  state = _read(params)
  if state.get('boot') != boot_id() or state.get('effective') != 'scarab':
    return
  state.update(state='ready', failed=False)
  _write(params, state)


def internal_failed():
  params = Params()
  state = _read(params)
  if state.get('boot') != boot_id():
    state = {'boot': boot_id(), 'requested': requested_id(params)}
  state.update(effective='cd210', state='fallback', failed=True)
  _write(params, state)


def defer_until_offroad():
  """Use CD210 for this ignition while a missing Scarab artifact is prepared."""
  params = Params()
  state = _read(params)
  if state.get('boot') != boot_id():
    state = {'boot': boot_id(), 'requested': requested_id(params)}
  if state.get('requested') == 'scarab':
    state.update(effective='cd210', state='deferred', failed=False)
    _write(params, state)


def retry_deferred():
  """Re-evaluate a deferred selection before an explicit offroad precompile."""
  params = Params()
  state = _read(params)
  if state.get('boot') == boot_id() and state.get('state') == 'deferred':
    requested = requested_id(params)
    state.update(requested=requested, effective=requested, state='selected', failed=False)
    _write(params, state)
    return requested
  return freeze()
