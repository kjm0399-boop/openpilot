#!/usr/bin/env python3
"""Exercise device_build.sh native-input classification in temporary Git repos."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BUILD = (ROOT / "rust/tools/device_build.sh").read_text()
MATCH = re.search(r"(?ms)^native_inputs_changed\(\) \{\n.*?^\}", BUILD)
if MATCH is None:
  raise SystemExit("native_inputs_changed function not found")
FUNCTION = MATCH.group(0)


def git(repo, *args):
  return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def check_case(changed_paths, native, missing_base=False):
  with tempfile.TemporaryDirectory(prefix="build-cache-test-") as temporary:
    repo = Path(temporary)
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "build-cache-test@example.invalid")
    git(repo, "config", "user.name", "Build Cache Test")
    (repo / "base.txt").write_text("base\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")

    for name in changed_paths:
      path = repo / name
      path.parent.mkdir(parents=True, exist_ok=True)
      path.write_text("changed\n")
    if changed_paths:
      git(repo, "add", "-A")
      git(repo, "commit", "-qm", "change inputs")
    base_arg = "deadbeef" if missing_base else base
    script = FUNCTION + '\nhead=$(git rev-parse HEAD)\nnative_inputs_changed "$BASE"\n'
    result = subprocess.run(["bash", "-c", script], cwd=repo,
                            env=os.environ | {"BASE": base_arg}, check=False)
    expected = 0 if native else 1
    if result.returncode != expected:
      raise AssertionError(
        f"native_inputs_changed({changed_paths!r}, missing_base={missing_base}) "
        f"returned {result.returncode}, expected {expected}"
      )


def main():
  check_case([], native=False)  # same commit: skip Cargo
  check_case(["openpilot/selfdrive/modeld/modeld.py"], native=False)
  check_case(["openpilot/selfdrive/ui/qt/offroad/settings.json"], native=False)
  check_case(["rust/crates/example/src/lib.rs"], native=True)
  check_case(["openpilot/common/example.cpp"], native=True)
  check_case(["openpilot/system/example.S"], native=True)
  check_case(["third_party/CMakeLists.txt"], native=True)
  check_case(["rust/ci/runtime/build-args.json"], native=True)
  check_case(["rust/crates/example/Cargo.toml"], native=True)
  check_case(["panda/board/example.c"], native=True)
  check_case([], native=True, missing_base=True)  # unknown stamp must rebuild
  print("PASS device build cache classifier: Python-only skip, native rebuild, unknown-base rebuild")


if __name__ == "__main__":
  main()
