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


def test_internal_model_id_freezes_first_request_and_readiness_waits_for_worker(monkeypatch):
  params = FakeParams()
  current_boot = ['boot-ready']
  monkeypatch.setattr(selection, 'Params', lambda: params)
  monkeypatch.setattr(selection, 'boot_id', lambda: current_boot[0])

  # Planner may start before modeld. First selector access freezes the request,
  # but Scarab-specific controls remain disabled until worker initialization.
  assert selection.internal_id() == 'scarab'
  assert selection.status()['state'] == 'selected'
  assert not selection.is_ready()

  params.requested = 0
  assert selection.internal_id() == 'scarab'  # selection is immutable this boot
  assert not selection.is_ready()

  selection.mark_ready()
  assert selection.is_ready()

  selection.internal_failed()
  assert selection.internal_id() == 'cd210'
  assert not selection.is_ready()


def test_scarab_first_compile_can_defer_onroad_and_retry_offroad(monkeypatch):
  params = FakeParams()
  current_boot = ['boot-deferred']
  monkeypatch.setattr(selection, 'Params', lambda: params)
  monkeypatch.setattr(selection, 'boot_id', lambda: current_boot[0])

  assert selection.freeze() == 'scarab'
  selection.defer_until_offroad()
  assert selection.internal_id() == 'cd210'
  assert selection.status()['state'] == 'deferred'
  assert not selection.is_ready()

  assert selection.retry_deferred() == 'scarab'
  assert selection.internal_id() == 'scarab'
  assert selection.status()['state'] == 'selected'
  assert not selection.is_ready()
  selection.mark_ready()
  assert selection.is_ready()


def test_deferred_retry_respects_changed_cd210_setting(monkeypatch):
  params = FakeParams()
  current_boot = ['boot-deferred-cd210']
  monkeypatch.setattr(selection, 'Params', lambda: params)
  monkeypatch.setattr(selection, 'boot_id', lambda: current_boot[0])

  assert selection.freeze() == 'scarab'
  selection.defer_until_offroad()
  params.requested = 0

  assert selection.retry_deferred() == 'cd210'
  assert selection.internal_id() == 'cd210'
  assert selection.status()['state'] == 'selected'
