import hashlib

import pytest

from openpilot.selfdrive.modeld import cheddar_runtime as runtime
from openpilot.selfdrive.modeld import internal_model as internal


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


def test_compiler_or_camera_layout_change_invalidates_compiled_scarab(tmp_path, monkeypatch):
  _, _, runtime_file, system_file = setup_identity_tree(tmp_path, monkeypatch)
  first = internal.compile_identity("QCOM")
  runtime_file.write_text("pinned runtime compiler v2")
  assert internal.compile_identity("QCOM") != first

  second = internal.compile_identity("QCOM")
  system_file.write_text("NV12 layout v2")
  assert internal.compile_identity("QCOM") != second


def test_replaced_onnx_is_rejected_before_cache_reuse(tmp_path, monkeypatch):
  _, model, _, _ = setup_identity_tree(tmp_path, monkeypatch)
  model.write_bytes(b"unapproved replacement model")
  with pytest.raises(ValueError, match="unexpected Scarab ONNX SHA-256"):
    internal.compile_identity("QCOM")
