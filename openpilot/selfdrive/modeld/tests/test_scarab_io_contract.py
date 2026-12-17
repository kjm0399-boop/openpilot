import numpy as np
import pytest

from openpilot.selfdrive.modeld.output_validation import validate_compiled_output
from openpilot.selfdrive.modeld import cheddar_adapter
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



def valid_bundle_contract(monkeypatch):
  from openpilot.selfdrive.modeld.cheddar_runtime import CHECKPOINT, MODEL_SHA256, REVISION
  states = {
    "state_img_q": ((2, 5, 6, 128, 256), "uint8"),
    "state_desire_q": ((132, 1, 8), "float32"),
    "state_feat_q": ((128, 1, 512), "float32"),
  }
  specs = {"new_img": ((2, 6, 128, 256), "uint8", "CPU")}
  specs.update({name: (shape, dtype, "CPU") for name, (shape, dtype) in states.items()})
  pairs = {name: "next_" + name for name in states}
  slices = {name: slice(index, index + 1) for index, name in enumerate(
    ("pose", "wide_from_device_euler", "road_transform", "lane_lines", "road_edges",
     "lane_lines_prob", "desire_pred", "meta", "lead_prob", "lead", "plan", "desire_state"))}
  slices["action"] = slice(12, 14)
  monkeypatch.setattr(cheddar_adapter, "model_metadata",
                      lambda bundle, device: (CHECKPOINT, slices, pairs, 2580))
  output_specs = {"outputs": ((1, 2580), "float32", "CPU")}
  output_specs.update({"next_" + name: (shape, dtype, "CPU") for name, (shape, dtype) in states.items()})
  return {"model_sha256": MODEL_SHA256, "runtime_revision": REVISION,
          "input_specs": specs, "output_specs": output_specs}


def test_scarab_bundle_contract_accepts_pinned_recurrent_and_parser_contract(monkeypatch):
  bundle = valid_bundle_contract(monkeypatch)
  device, checkpoint, slices, pairs, count = cheddar_adapter.validate_scarab_bundle_contract(bundle)
  assert device == "CPU"
  assert count == 2580
  assert len(slices) == 13
  assert set(pairs) == {"state_img_q", "state_desire_q", "state_feat_q"}


def test_scarab_bundle_contract_rejects_wrong_model_identity(monkeypatch):
  bundle = valid_bundle_contract(monkeypatch)
  bundle["model_sha256"] = "0" * 64
  with pytest.raises(ValueError, match="identity"):
    cheddar_adapter.validate_scarab_bundle_contract(bundle)


def test_scarab_bundle_contract_rejects_wrong_recurrent_state_shape(monkeypatch):
  bundle = valid_bundle_contract(monkeypatch)
  bundle["input_specs"]["state_img_q"] = ((1, 5, 6, 128, 256), "uint8", "CPU")
  with pytest.raises(ValueError, match="recurrent contract"):
    cheddar_adapter.validate_scarab_bundle_contract(bundle)


def test_scarab_bundle_contract_rejects_missing_action_output(monkeypatch):
  bundle = valid_bundle_contract(monkeypatch)
  original = cheddar_adapter.model_metadata
  def missing_action(bundle, device):
    checkpoint, slices, pairs, count = original(bundle, device)
    slices.pop("action")
    return checkpoint, slices, pairs, count
  monkeypatch.setattr(cheddar_adapter, "model_metadata", missing_action)
  with pytest.raises(ValueError, match="action output contract"):
    cheddar_adapter.validate_scarab_bundle_contract(bundle)


def test_scarab_bundle_contract_rejects_missing_parser_output(monkeypatch):
  bundle = valid_bundle_contract(monkeypatch)
  original = cheddar_adapter.model_metadata
  def missing_output(bundle, device):
    checkpoint, slices, pairs, count = original(bundle, device)
    slices.pop("plan")
    return checkpoint, slices, pairs, count
  monkeypatch.setattr(cheddar_adapter, "model_metadata", missing_output)
  with pytest.raises(ValueError, match="parser output names"):
    cheddar_adapter.validate_scarab_bundle_contract(bundle)



def test_scarab_bundle_contract_rejects_wrong_flat_output_shape(monkeypatch):
  bundle = valid_bundle_contract(monkeypatch)
  bundle["output_specs"]["outputs"] = ((1, 2579), "float32", "CPU")
  with pytest.raises(ValueError, match="flattened output tensor"):
    cheddar_adapter.validate_scarab_bundle_contract(bundle)


def test_scarab_bundle_contract_rejects_wrong_recurrent_output_alias(monkeypatch):
  bundle = valid_bundle_contract(monkeypatch)
  bundle["output_specs"]["next_state_feat_q"] = ((128, 1, 256), "float32", "CPU")
  with pytest.raises(ValueError, match="recurrent output alias"):
    cheddar_adapter.validate_scarab_bundle_contract(bundle)
