import numpy as np
import pytest

from openpilot.selfdrive.modeld.output_validation import validate_compiled_output
from openpilot.selfdrive.modeld.parse_model_outputs import Parser


def synthetic_outputs():
  sizes = {
    "pose": 12, "wide_from_device_euler": 6, "road_transform": 12,
    "lane_lines": 528, "road_edges": 264, "lane_lines_prob": 4,
    "desire_pred": 32, "meta": 55, "lead_prob": 3, "lead": 144,
    "plan": 990, "desire_state": 8,
  }
  return {name: np.zeros((1, size), dtype=np.float32) for name, size in sizes.items()}


def test_scarab_output_names_and_tensor_shapes_match_modelv2_parser():
  outputs = Parser().parse_outputs(synthetic_outputs())
  assert outputs["pose"].shape == (1, 6)
  assert outputs["wide_from_device_euler"].shape == (1, 3)
  assert outputs["road_transform"].shape == (1, 6)
  assert outputs["lane_lines"].shape == (1, 4, 33, 2)
  assert outputs["road_edges"].shape == (1, 2, 33, 2)
  assert outputs["desire_pred"].shape == (1, 4, 8)
  assert outputs["lead"].shape == (1, 3, 6, 4)
  assert outputs["plan"].shape == (1, 33, 15)
  assert outputs["desire_state"].shape == (1, 8)


def test_scarab_parser_rejects_missing_required_output():
  outputs = synthetic_outputs()
  del outputs["plan"]
  with pytest.raises(ValueError, match="Missing output plan"):
    Parser().parse_outputs(outputs)


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_compiled_output_rejects_non_finite_values(bad):
  values = np.zeros(2580, dtype=np.float32)
  values[17] = bad
  with pytest.raises(ValueError, match="invalid precompiled model output"):
    validate_compiled_output(values, 2580)


def test_compiled_output_rejects_wrong_flattened_count():
  with pytest.raises(ValueError, match="count=2579"):
    validate_compiled_output(np.zeros(2579, dtype=np.float32), 2580)


def test_compiled_output_accepts_exact_finite_contract():
  result = np.zeros(2580, dtype=np.float32)
  validate_compiled_output(result, 2580)
