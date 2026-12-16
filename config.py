"""
Open Notebook Plugin - Configuration Helpers

Provides typed access to plugin settings with sensible defaults.
All tools import from this module — never access config directly.
"""

import os
from urllib.parse import urlsplit, urlunsplit

from agent import Agent
from helpers import plugins

PLUGIN_NAME = "open_notebook"

# Custom URL option limits
MAX_CUSTOM_URLS = 10
MAX_URL_LENGTH = 2048
MAX_NAME_LENGTH = 64
ALLOWED_SCHEMES = ("http", "https")

DEFAULT_API_URL = "http://localhost:5055"


def _get_config(agent: Agent) -> dict:
    """Get the plugin config dict."""
    return plugins.get_plugin_config(PLUGIN_NAME, agent=agent) or {}


# ---------------------------------------------------------------------------
# Custom URL options
# ---------------------------------------------------------------------------


def normalize_url(url: str) -> str:
    """Normalize and validate a backend base URL.

    Accepts only http/https URLs. Surrounding whitespace is trimmed, scheme and
    host are lowercased, a trailing slash on the base path is removed. Rejects
    embedded credentials, queries, fragments and URL-less input.

    Raises ValueError with a user-facing message when the URL is unusable.
    """
    if not isinstance(url, str):
        raise ValueError("URL must be text")

    candidate = url.strip()
    if not candidate:
        raise ValueError("URL cannot be empty")
    if len(candidate) > MAX_URL_LENGTH:
        raise ValueError(f"URL cannot exceed {MAX_URL_LENGTH} characters")

    parsed = urlsplit(candidate)

    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        raise ValueError("URL must start with http:// or https://")

    if parsed.username or parsed.password:
        raise ValueError("URL cannot contain credentials")

    if parsed.query or parsed.fragment:
        raise ValueError("URL cannot contain a query string or fragment")

    host = parsed.hostname
    if not host:
        raise ValueError("URL must include a host")
    if any(ch.isspace() for ch in host):
        raise ValueError("URL host is invalid")

    try:
        port = parsed.port
    except ValueError:
        raise ValueError("URL port is invalid") from None

    host_text = f"[{host}]" if ":" in host else host
    netloc = f"{host_text}:{port}" if port else host_text

    path = parsed.path.rstrip("/")

    normalized = urlunsplit((scheme, netloc, path, "", ""))
    if len(normalized) > MAX_URL_LENGTH:
        raise ValueError(f"URL cannot exceed {MAX_URL_LENGTH} characters")
    return normalized


def validate_custom_url(entry) -> str | None:
    """Return an error message for an invalid custom URL entry, else None."""
    if not isinstance(entry, dict):
        return "Each custom URL must have a name and a URL"

    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        return "Name is required"
    if len(name.strip()) > MAX_NAME_LENGTH:
        return f"Name cannot exceed {MAX_NAME_LENGTH} characters"

    url = entry.get("url")
    if not isinstance(url, str) or not url.strip():
        return "URL is required"

    try:
        normalize_url(url)
    except ValueError as exc:
        return str(exc)
    return None


def get_custom_urls(agent: Agent) -> list[dict]:
    """Get the sanitized list of custom URLs from config.

    Missing or malformed values return []. Invalid or duplicate entries are
    dropped so a bad stored value can never break config reads.
    """
    raw = _get_config(agent).get("custom_urls")
    if not isinstance(raw, list):
        return []

    entries: list[dict] = []
    seen: set[str] = set()
    for item in raw:
        if len(entries) >= MAX_CUSTOM_URLS:
            break
        if validate_custom_url(item):
            continue
        name = item["name"].strip()
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        entries.append({"name": name, "url": normalize_url(item["url"])})
    return entries


def get_active_custom_url(agent: Agent) -> str | None:
    """Return the URL of the selected custom entry, or None when unset/missing."""
    active = _get_config(agent).get("custom_urls_active")
    if not isinstance(active, str) or not active.strip():
        return None
    key = active.strip().casefold()
    for entry in get_custom_urls(agent):
        if entry["name"].casefold() == key:
            return entry["url"]
    return None


def _base_api_url(agent: Agent) -> str:
    """The configured api_url, env override, or built-in default."""
    cfg = _get_config(agent)
    api_url = cfg.get("api_url")
    if api_url:
        return api_url

    env_url = os.environ.get("OPEN_NOTEBOOK_API_URL")
    if env_url:
        return env_url

    # Default to localhost for local/container-native setups; Docker Desktop users
    # can override via config or OPEN_NOTEBOOK_API_URL.
    return DEFAULT_API_URL


def get_effective_api_url(agent: Agent) -> str:
    """Resolve the backend URL: active custom URL, then api_url, env, default."""
    active = get_active_custom_url(agent)
    if active:
        return active
    return _base_api_url(agent)


def get_api_url(agent: Agent) -> str:
    """Get the configured Open Notebook API URL."""
    return get_effective_api_url(agent)


def is_read_only(agent: Agent) -> bool:
    """Check if the plugin is in read-only mode."""
    return _get_config(agent).get("read_only", False)


def needs_confirmation(agent: Agent) -> bool:
    """Check if confirmations are enabled for destructive operations."""
    return _get_config(agent).get("confirmations", True)