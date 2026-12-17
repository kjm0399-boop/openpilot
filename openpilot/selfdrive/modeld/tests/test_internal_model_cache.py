import hashlib
import sys
from types import ModuleType

import pytest

from openpilot.selfdrive.modeld import cheddar_runtime as runtime
from openpilot.selfdrive.modeld import internal_model as internal
from openpilot.selfdrive.modeld import internal_model_selection as selection


def setup_identity_tree(tmp_path, monkeypatch):
  root = tmp_path / "openpilot" / "selfdrive" / "modeld"
  root.mkdir(parents=True)
  (root / "precompiled_artifact.py").write_text("compile warp v1")
  system_file = tmp_path / "openpilot" / "system" / "camerad" / "cameras" / "nv12_info.py"
  system_file.parent.mkdir(parents=True)
  system_file.write_text("NV12 layout v1")
  runtime_file = tmp_path / "cheddar_runtime.py"
  runtime_file.write_text("pinned runtime compiler v1")
  model = root / "models" / "scarab.onnx"
  model.parent.mkdir()
  model.write_bytes(b"verified Scarab model bytes")
  digest = hashlib.sha256(model.read_bytes()).hexdigest()

  monkeypatch.setattr(internal, "ROOT", root)
  monkeypatch.setattr(internal, "MODEL", model)
  monkeypatch.setattr(runtime, "__file__", str(runtime_file))
  monkeypatch.setattr(runtime, "MODEL_SHA256", digest)
  monkeypatch.setattr(runtime, "REVISION", "tinygrad-revision")
  monkeypatch.setattr(runtime, "ARCHIVE_SHA256", "archive-digest")
  return root, model, runtime_file, system_file


def test_runtime_only_source_changes_do_not_invalidate_compiled_scarab(tmp_path, monkeypatch):
  root, _, _, _ = setup_identity_tree(tmp_path, monkeypatch)
  first = internal.compile_identity("QCOM")

  # These files change inference IPC/host runtime behavior, not the compiled
  # ONNX policy/warp bundle. They must not cause a costly model recompilation.
  for name in ("cheddar_model.py", "cheddar_worker.py", "cheddar_adapter.py",
               "generic_model_runtime.py", "internal_model_selection.py"):
    (root / name).write_text("runtime-only edit")

  assert internal.compile_identity("QCOM") == first


def test_camera_layout_change_invalidates_compiled_scarab(tmp_path, monkeypatch):
  _, _, runtime_file, system_file = setup_identity_tree(tmp_path, monkeypatch)
  first = internal.compile_identity("QCOM")
  runtime_file.write_text("runtime implementation update")
  assert internal.compile_identity("QCOM") == first

  system_file.write_text("NV12 layout v2")
  assert internal.compile_identity("QCOM") != first


def test_replaced_onnx_is_rejected_before_cache_reuse(tmp_path, monkeypatch):
  _, model, _, _ = setup_identity_tree(tmp_path, monkeypatch)
  model.write_bytes(b"unapproved replacement model")
  with pytest.raises(ValueError, match="unexpected Scarab ONNX SHA-256"):
    internal.compile_identity("QCOM")



def test_worker_startup_failure_keeps_compiled_cache(tmp_path, monkeypatch):
  artifact = tmp_path / "scarab_tinygrad.pkl"
  marker = artifact.with_suffix(".stamp")
  marker.write_text("valid-compile-identity")
  monkeypatch.setattr(internal, "ARTIFACT", artifact)
  monkeypatch.setattr(selection, "internal_id", lambda: "scarab")
  monkeypatch.setattr(selection, "internal_failed", lambda: None)

  module = ModuleType("openpilot.selfdrive.modeld.cheddar_model")

  class BrokenWorker:
    def __init__(self, *args):
      raise RuntimeError("temporary worker startup failure")

  module.CheddarModelState = BrokenWorker
  monkeypatch.setitem(sys.modules, module.__name__, module)

  fallback = object()
  assert internal.load(1928, 1208, lambda width, height, usbgpu: fallback) is fallback
  assert marker.read_text() == "valid-compile-identity"



def test_normal_modeld_startup_never_compiles_missing_scarab_even_offroad(tmp_path, monkeypatch):
  from openpilot.selfdrive.modeld import internal_model_selection as selection
  from openpilot.selfdrive.modeld import helpers

  artifact = tmp_path / "scarab_tinygrad.pkl"
  monkeypatch.setattr(internal, "ARTIFACT", artifact)
  monkeypatch.setattr(internal, "compile_identity", lambda device: "compile-id")
  monkeypatch.setattr(selection, "status", lambda: {})
  monkeypatch.setattr(selection, "freeze", lambda: "scarab")
  deferred = []
  monkeypatch.setattr(selection, "defer_until_offroad", lambda: deferred.append(True))
  monkeypatch.setattr(selection, "Params", lambda: type("P", (), {"get_bool": lambda self, key: False})())
  monkeypatch.setattr(helpers, "get_tg_input_devices", lambda *args, **kwargs: {"WARP_DEV": "QCOM"})
  monkeypatch.setattr(internal.runtime, "ensure_runtime", lambda *args: pytest.fail("runtime must not be installed during normal modeld startup"))

  internal.prepare()

  assert deferred == [True]
  assert not artifact.exists()
  assert not artifact.with_suffix(".stamp").exists()
