import json

from openpilot.selfdrive.modeld import internal_model_selection as selection


class FakeParams:
  def __init__(self):
    self.values = {}
    self.requested = 1

  def get(self, key):
    return self.values.get(key)

  def get_int(self, key):
    return self.requested

  def put(self, key, value):
    self.values[key] = value


def test_internal_model_selection_freezes_and_falls_back_per_boot(monkeypatch):
  params = FakeParams()
  current_boot = ['boot-a']
  monkeypatch.setattr(selection, 'Params', lambda: params)
  monkeypatch.setattr(selection, 'boot_id', lambda: current_boot[0])

  assert selection.freeze() == 'scarab'
  selection.mark_ready()
  assert selection.status()['state'] == 'ready'

  selection.internal_failed()
  assert selection.internal_id() == 'cd210'
  assert selection.freeze() == 'cd210'

  current_boot[0] = 'boot-b'
  assert selection.freeze() == 'scarab'
  assert selection.internal_id() == 'scarab'
