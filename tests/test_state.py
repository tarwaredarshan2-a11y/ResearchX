import json

import pytest

import backend.utils.orchestrator as orchestrator_module
from backend.utils.orchestrator import load_state, save_state


def test_load_state_reports_corrupt_json_without_resetting(monkeypatch, tmp_path):
    state_file = tmp_path / "state.json"
    state_file.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(orchestrator_module, "STATE_FILE", state_file)

    with pytest.raises(RuntimeError, match="Could not read ResearchX state file"):
        load_state()

    assert state_file.read_text(encoding="utf-8") == "{not valid json"


def test_load_state_adds_defaults_for_older_state(monkeypatch, tmp_path):
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"papers": []}), encoding="utf-8")
    monkeypatch.setattr(orchestrator_module, "STATE_FILE", state_file)

    assert load_state() == {"papers": [], "last_analysis": {}}


def test_save_state_replaces_state_file_atomically(monkeypatch, tmp_path):
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(orchestrator_module, "STATE_FILE", state_file)
    state = {"papers": [], "last_analysis": {"answer": "Saved"}}

    save_state(state)

    assert json.loads(state_file.read_text(encoding="utf-8")) == state
    assert list(tmp_path.iterdir()) == [state_file]
