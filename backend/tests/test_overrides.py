"""Settings saved in the app reach every process (the worker re-applies them before each job)."""

import json

from app import overrides
from app.config import get_settings


def test_saved_settings_apply_over_launch_settings(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "data_dir", tmp_path)
    monkeypatch.setattr(s, "embedding_base_url", "")
    monkeypatch.setattr(overrides, "_defaults", {})
    overrides.defaults()  # launch settings, as at process start

    # Another process (the API) saves a change...
    (tmp_path / "state.json").write_text(
        json.dumps({"config": {"embedding_base_url": "https://openrouter.ai/api/v1"}})
    )
    # ...and this one (the worker) picks it up before its next job.
    overrides.apply()
    assert s.embedding_base_url == "https://openrouter.ai/api/v1"

    # Removing the override goes back to the launch value.
    (tmp_path / "state.json").write_text(json.dumps({"config": {}}))
    overrides.apply()
    assert s.embedding_base_url == ""


def test_api_base_adds_v1_only_without_a_path():
    assert overrides.api_base("http://127.0.0.1:1234") == "http://127.0.0.1:1234/v1"
    assert overrides.api_base("http://127.0.0.1:1234/") == "http://127.0.0.1:1234/v1"
    assert overrides.api_base("http://127.0.0.1:1234/v1/") == "http://127.0.0.1:1234/v1"
    assert overrides.api_base("https://openrouter.ai/api/v1") == "https://openrouter.ai/api/v1"
    assert overrides.api_base("") == ""
