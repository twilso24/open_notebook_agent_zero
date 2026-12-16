"""Custom URL options contract.

Users can configure multiple named Open Notebook backend base URLs and pick one
as the active backend. Validation must be enforced in the plugin config helpers
so the UI and the server agree on what a usable URL is.
"""

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402


@pytest.fixture()
def cfg(monkeypatch):
    state = {}

    def fake_get_config(agent=None):
        return state

    monkeypatch.setattr(config, "_get_config", fake_get_config)
    return state


# --- normalize_url ---------------------------------------------------------


def test_normalize_url_trims_and_strips_trailing_slash():
    assert config.normalize_url("  http://host.docker.internal:5055/  ") == (
        "http://host.docker.internal:5055"
    )


def test_normalize_url_lowercases_scheme_and_host():
    assert config.normalize_url("HTTPS://Example.COM/on/") == "https://example.com/on"


def test_normalize_url_keeps_base_path():
    assert config.normalize_url("http://example.com/on") == "http://example.com/on"


def test_normalize_url_rejects_bad_schemes():
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "ftp://host:21", "data:text/html,x"):
        with pytest.raises(ValueError):
            config.normalize_url(bad)


def test_normalize_url_rejects_embedded_credentials():
    with pytest.raises(ValueError):
        config.normalize_url("http://user:pass@example.com")


def test_normalize_url_rejects_empty_and_hostless():
    for bad in ("", "   ", "http://", "not a url", "example.com"):
        with pytest.raises(ValueError):
            config.normalize_url(bad)


def test_normalize_url_rejects_query_and_fragment():
    for bad in ("http://example.com/?x=1", "http://example.com/#frag"):
        with pytest.raises(ValueError):
            config.normalize_url(bad)


def test_normalize_url_rejects_overlong_url():
    with pytest.raises(ValueError):
        config.normalize_url("http://example.com/" + "a" * config.MAX_URL_LENGTH)


# --- validate_custom_url ---------------------------------------------------


def test_validate_custom_url_accepts_valid_entry():
    assert config.validate_custom_url({"name": "Work", "url": "https://on.example.com"}) is None


def test_validate_custom_url_rejects_missing_name_or_url():
    assert config.validate_custom_url({"name": "", "url": "http://x:5055"})
    assert config.validate_custom_url({"name": "Work", "url": ""})
    assert config.validate_custom_url({"name": "Work"})
    assert config.validate_custom_url("http://x:5055")


def test_validate_custom_url_rejects_overlong_name():
    assert config.validate_custom_url({"name": "n" * (config.MAX_NAME_LENGTH + 1), "url": "http://x:5055"})


# --- get_custom_urls -------------------------------------------------------


def test_get_custom_urls_returns_empty_for_missing_or_malformed(cfg):
    assert config.get_custom_urls(None) == []
    cfg["custom_urls"] = "http://x:5055"
    assert config.get_custom_urls(None) == []


def test_get_custom_urls_drops_invalid_rows(cfg):
    cfg["custom_urls"] = [
        {"name": "Good", "url": "http://good:5055/"},
        {"name": "", "url": "http://nameless:5055"},
        {"name": "Bad", "url": "javascript:alert(1)"},
    ]
    assert config.get_custom_urls(None) == [{"name": "Good", "url": "http://good:5055"}]


def test_get_custom_urls_drops_duplicate_names(cfg):
    cfg["custom_urls"] = [
        {"name": "Work", "url": "http://a:5055"},
        {"name": "work", "url": "http://b:5055"},
    ]
    assert config.get_custom_urls(None) == [{"name": "Work", "url": "http://a:5055"}]


def test_get_custom_urls_enforces_max_count(cfg):
    cfg["custom_urls"] = [
        {"name": f"n{i}", "url": f"http://h{i}:5055"} for i in range(config.MAX_CUSTOM_URLS + 3)
    ]
    assert len(config.get_custom_urls(None)) == config.MAX_CUSTOM_URLS


# --- active URL / effective API URL ---------------------------------------


def test_get_active_custom_url_matches_name_case_insensitively(cfg):
    cfg["custom_urls"] = [{"name": "Work", "url": "http://work:5055"}]
    cfg["custom_urls_active"] = "work"
    assert config.get_active_custom_url(None) == "http://work:5055"


def test_get_active_custom_url_returns_none_when_missing(cfg):
    cfg["custom_urls"] = [{"name": "Work", "url": "http://work:5055"}]
    cfg["custom_urls_active"] = "Unknown"
    assert config.get_active_custom_url(None) is None
    cfg["custom_urls_active"] = ""
    assert config.get_active_custom_url(None) is None


def test_effective_api_url_prefers_active_custom_url(cfg, monkeypatch):
    monkeypatch.delenv("OPEN_NOTEBOOK_API_URL", raising=False)
    cfg["api_url"] = "http://base:5055"
    cfg["custom_urls"] = [{"name": "Work", "url": "http://work:5055"}]
    cfg["custom_urls_active"] = "Work"
    assert config.get_effective_api_url(None) == "http://work:5055"
    assert config.get_api_url(None) == "http://work:5055"


def test_effective_api_url_falls_back_to_api_url(cfg, monkeypatch):
    monkeypatch.delenv("OPEN_NOTEBOOK_API_URL", raising=False)
    cfg["api_url"] = "http://base:5055"
    cfg["custom_urls"] = [{"name": "Work", "url": "http://work:5055"}]
    cfg["custom_urls_active"] = "Gone"
    assert config.get_effective_api_url(None) == "http://base:5055"


def test_effective_api_url_falls_back_to_env_and_default(cfg, monkeypatch):
    monkeypatch.setenv("OPEN_NOTEBOOK_API_URL", "http://env:5055")
    assert config.get_effective_api_url(None) == "http://env:5055"
    monkeypatch.delenv("OPEN_NOTEBOOK_API_URL", raising=False)
    assert config.get_effective_api_url(None) == "http://localhost:5055"


# --- static contracts ------------------------------------------------------


def test_plugin_manifest_declares_custom_url_settings():
    text = (ROOT / "plugin.yaml").read_text()
    assert "custom_urls:" in text
    assert "custom_urls_active:" in text


def test_default_config_has_custom_urls_defaults():
    text = (ROOT / "default_config.yaml").read_text()
    assert "custom_urls: []" in text
    assert "custom_urls_active: \"\"" in text or "custom_urls_active: ''" in text


def test_settings_ui_screen_exists_and_edits_custom_urls():
    html = (ROOT / "webui" / "config.html").read_text()
    assert "config.custom_urls" in html
    assert "custom_urls_active" in html
    assert "addRow" in html and "removeRow" in html


def test_proxy_resolves_url_through_plugin_config():
    src = (ROOT / "api" / "proxy.py").read_text()
    assert "get_effective_api_url" in src


def test_hooks_use_effective_api_url():
    src = (ROOT / "hooks.py").read_text()
    assert "get_effective_api_url" in src
