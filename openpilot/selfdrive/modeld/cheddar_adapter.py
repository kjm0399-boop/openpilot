"""Official state aliases and transfers for the internal Scarab model."""
import pickle
import numpy as np

from openpilot.selfdrive.modeld.cheddar_runtime import CHECKPOINT, MODEL_SHA256, REVISION
from openpilot.selfdrive.modeld.generic_model_runtime import GenericModelRuntime, host_input_layout, input_view, model_metadata
from openpilot.selfdrive.modeld.precompiled_artifact import prepare_jit


def validate_scarab_bundle_contract(bundle):
  """Validate the serialized model contract before allocating accelerator tensors."""
  if bundle.get('model_sha256') != MODEL_SHA256 or bundle.get('runtime_revision') != REVISION:
    raise ValueError('internal model/runtime identity mismatch')
  specs = bundle['input_specs']
  device = specs['new_img'][2]
  if device.split(':')[0] not in ('QCOM', 'CPU', 'METAL', 'CUDA', 'NV'):
    raise ValueError('unsupported internal model device')
  checkpoint, output_slices, state_pairs, count = model_metadata(bundle, device=device)
  if checkpoint != CHECKPOINT or count != 2580:
    raise ValueError('internal model output contract mismatch')
  expected = {'state_img_q': ((2, 5, 6, 128, 256), 'uint8'),
              'state_desire_q': ((132, 1, 8), 'float32'), 'state_feat_q': ((128, 1, 512), 'float32')}
  if set(state_pairs) != set(expected) or any(
    name not in specs or tuple(specs[name][0]) != shape or np.dtype(specs[name][1]) != np.dtype(dtype)
    for name, (shape, dtype) in expected.items()):
    raise ValueError('internal model recurrent contract mismatch')
  output_specs = bundle['output_specs']
  flat_output = output_specs.get('outputs')
  if (flat_output is None or tuple(flat_output[0]) != (1, 2580)
      or np.dtype(flat_output[1]) != np.dtype('float32') or flat_output[2] != device):
    raise ValueError('internal model flattened output tensor contract mismatch')
  for state_name, next_name in state_pairs.items():
    source, target = specs[state_name], output_specs.get(next_name)
    if (target is None or tuple(source[0]) != tuple(target[0])
        or np.dtype(source[1]) != np.dtype(target[1]) or source[2] != target[2]):
      raise ValueError(f'internal model recurrent output alias mismatch: {state_name}')
  required_outputs = {'pose', 'wide_from_device_euler', 'road_transform', 'lane_lines',
                      'road_edges', 'lane_lines_prob', 'desire_pred', 'meta', 'lead_prob',
                      'lead', 'plan', 'desire_state'}
  if not required_outputs.issubset(output_slices):
    raise ValueError('internal model parser output names mismatch')
  action_slice = output_slices.get('action')
  if action_slice is None or action_slice.stop - action_slice.start != 2:
    raise ValueError(f'internal model action output contract mismatch: action={action_slice!r}, available={sorted(output_slices)}')
  for name, section in output_slices.items():
    if section.start is None or section.stop is None or section.start < 0 or section.stop > count or section.stop <= section.start:
      raise ValueError(f'invalid internal model output slice: {name}')
  return device, checkpoint, output_slices, state_pairs, count


class CheddarAdapter(GenericModelRuntime):
  def __init__(self, bundle, width, height):
    from tinygrad import Tensor
    from openpilot.system.camerad.cameras.nv12_info import get_nv12_info

    self.device, self.checkpoint, self.output_slices, self.state_pairs, self.count = validate_scarab_bundle_contract(bundle)
    self.specs = bundle['input_specs']
    stride, yh, uvh, _ = get_nv12_info(width, height)
    self.frame_size = stride * (yh + uvh)
    self.input_shapes = {'img': [self.frame_size], 'big_img': [self.frame_size]}
    self.packed, self.views, self.frames_offset = host_input_layout(self.specs, self.frame_size, self.state_pairs)
    self.queues = {name: Tensor(np.zeros(shape, dtype=dtype), device=device).realize()
                   for name, (shape, dtype, device) in self.specs.items() if name in self.state_pairs}
    self.outputs = {name: Tensor(np.zeros(shape, dtype=dtype), device=device).realize()
                    for name, (shape, dtype, device) in bundle['output_specs'].items() if name not in self.state_pairs.values()}
    for name, next_name in self.state_pairs.items():
      state = self.queues[name]
      self.outputs[next_name] = input_view(state._buffer(), state.shape, state.dtype)
    self.run_model = prepare_jit(bundle['run'])
    self.run_warp = prepare_jit(pickle.loads(bundle['warps'][(width, height)])['run'])
    self.compiled_copies = True
