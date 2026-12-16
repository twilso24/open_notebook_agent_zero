"""Open Notebook Reverse Proxy API.

Proxies all requests from the frontend through Agent Zero's API port
so remote clients can reach the Open Notebook backend without
direct access to localhost:5055.

Frontend calls: POST /api/plugins/open_notebook/proxy
Body: { "method": "GET", "path": "/api/notebooks", "body": null, "headers": {} }

GET mode (for audio/binary): /api/plugins/open_notebook/proxy?__audio=1&path=/api/podcasts/episodes/.../audio
"""

import json as json_mod
import os
from typing import Any, Dict

import httpx
from flask import request as flask_request
from helpers.api import ApiHandler, Request, Response


def _resolve_api_url() -> str:
    """Resolve the backend URL: active custom URL, then api_url, env, default.

    Uses the plugin config helpers so custom URL validation and selection
    match what the tools use.
    """
    try:
        from usr.plugins.open_notebook import config as plugin_config
        return plugin_config.get_effective_api_url(None)
    except Exception:
        pass
    try:
        from helpers import plugins
        cfg = plugins.get_plugin_config("open_notebook") or {}
        url = cfg.get("api_url")
        if url:
            return url
    except Exception:
        pass
    return os.environ.get("OPEN_NOTEBOOK_API_URL", "http://host.docker.internal:5055")


class ProxyHandler(ApiHandler):
    """Reverse proxy for the Open Notebook backend service."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET", "POST"]

    @classmethod
    def requires_csrf(cls) -> bool:
        return False

    async def process(self, input: dict, request: Request) -> dict | Response:
        # GET mode: binary proxy for audio files
        if request.method == "GET":
            return await self._handle_binary_proxy(request)

        # POST mode: JSON proxy
        return await self._handle_json_proxy(input)

    async def _handle_binary_proxy(self, request: Request) -> Response:
        """Handle GET requests for binary content (audio files, etc.)."""
        path = request.args.get("path", "/")
        target_url = _resolve_api_url().rstrip("/") + "/" + path.lstrip("/")

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.get(target_url)

            content_type = resp.headers.get("content-type", "application/octet-stream")
            return Response(
                response=resp.content,
                status=resp.status_code,
                mimetype=content_type,
            )
        except httpx.ConnectError:
            return Response(
                response=json_mod.dumps({"ok": False, "error": "Backend unreachable"}),
                status=502,
                mimetype="application/json",
            )
        except Exception as e:
            return Response(
                response=json_mod.dumps({"ok": False, "error": str(e)}),
                status=500,
                mimetype="application/json",
            )

    async def _handle_json_proxy(self, input: dict) -> dict | Response:
        """Handle POST requests for JSON API calls."""
        method = input.get("method", "GET").upper()
        path = input.get("path", "/")
        body = input.get("body")
        extra_headers = input.get("headers", {})

        # Build target URL
        target_url = _resolve_api_url().rstrip("/") + "/" + path.lstrip("/")

        # Upload mode: body carries base64-encoded multipart parts
        if isinstance(body, dict) and body.get("__upload"):
            return await self._handle_upload_proxy(method, target_url, body, extra_headers)

        # Auto-inject speaker_profile for podcast generation
        if (
            method == "POST"
            and path.rstrip("/").endswith("/api/podcasts/generate")
            and isinstance(body, dict)
            and "speaker_profile" not in body
            and body.get("episode_profile")
        ):
            body = await self._inject_speaker_profile(body)

        # Build headers
        headers: Dict[str, str] = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        headers.update(extra_headers)

        # Build kwargs for httpx
        kwargs: Dict[str, Any] = {
            "method": method,
            "url": target_url,
            "headers": headers,
            "timeout": 30.0,
        }

        if body is not None and method in ("POST", "PUT", "PATCH"):
            if isinstance(body, (dict, list)):
                kwargs["json"] = body
            elif isinstance(body, str):
                kwargs["content"] = body
            else:
                kwargs["content"] = json_mod.dumps(body)

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.request(**kwargs)

            # Try to parse JSON
            content_type = resp.headers.get("content-type", "")
            if "application/json" in content_type:
                try:
                    data = resp.json()
                    return Response(
                        response=json_mod.dumps({
                            "_proxy_status": resp.status_code,
                            "_proxy_content_type": content_type,
                            "data": data,
                        }),
                        status=200,
                        mimetype="application/json",
                    )
                except Exception:
                    pass

            # Return raw content for non-JSON responses
            return Response(
                response=json_mod.dumps({
                    "_proxy_status": resp.status_code,
                    "_proxy_content_type": content_type,
                    "data": resp.text,
                }),
                status=200,
                mimetype="application/json",
            )

        except httpx.ConnectError:
            return Response(
                response=json_mod.dumps({
                    "ok": False,
                    "error": "Open Notebook backend unreachable on " + _resolve_api_url(),
                }),
                status=502,
                mimetype="application/json",
            )
        except Exception as e:
            return Response(
                response=json_mod.dumps({
                    "ok": False,
                    "error": f"Proxy error: {str(e)}",
                }),
                status=500,
                mimetype="application/json",
            )
 
    async def _inject_speaker_profile(self, body: dict) -> dict:
        """Fetch speaker_config from episode profile and inject speaker_profile."""
        episode_profile_name = body.get("episode_profile", "")
        if not episode_profile_name:
            return body
        try:
            async with httpx.AsyncClient(timeout=10.0) as c:
                resp = await c.get(f"{_resolve_api_url()}/api/episode-profiles")
                if resp.status_code == 200:
                    profiles = resp.json()
                    for p in profiles:
                        if p.get("name") == episode_profile_name:
                            speaker_config = p.get("speaker_config", "")
                            if speaker_config:
                                body["speaker_profile"] = speaker_config
                            break
        except Exception:
            pass
        return body

    async def _handle_upload_proxy(self, method: str, target_url: str, body: dict, extra_headers: dict) -> dict | Response:
         """Handle file uploads by reconstructing multipart/form-data from base64 parts."""
         import base64
 
         files = []
         data = {}
 
         for part in body.get("parts", []):
             name = part.get("name", "")
             ptype = part.get("type", "text")
             if ptype == "file":
                 raw = base64.b64decode(part.get("data", ""))
                 files.append((
                     name,
                     (part.get("filename", "upload"), raw, part.get("mime", "application/octet-stream")),
                 ))
             else:
                 data[name] = str(part.get("value", ""))
 
         headers: Dict[str, str] = {"Accept": "application/json"}
         headers.update(extra_headers)
         headers.pop("Content-Type", None)
 
         kwargs: Dict[str, Any] = {
             "method": method,
             "url": target_url,
             "headers": headers,
             "data": data,
             "files": files,
             "timeout": 120.0,
         }
 
         try:
             async with httpx.AsyncClient() as client:
                 resp = await client.request(**kwargs)
 
             content_type = resp.headers.get("content-type", "")
             if "application/json" in content_type:
                 try:
                     resp_data = resp.json()
                     return Response(
                         response=json_mod.dumps({
                             "_proxy_status": resp.status_code,
                             "_proxy_content_type": content_type,
                             "data": resp_data,
                         }),
                         status=200,
                         mimetype="application/json",
                     )
                 except Exception:
                     pass
 
             return Response(
                 response=json_mod.dumps({
                     "_proxy_status": resp.status_code,
                     "_proxy_content_type": content_type,
                     "data": resp.text,
                 }),
                 status=200,
                 mimetype="application/json",
             )
 
         except httpx.ConnectError:
             return Response(
                 response=json_mod.dumps({
                     "ok": False,
                     "error": "Open Notebook backend unreachable on " + _resolve_api_url(),
                 }),
                 status=502,
                 mimetype="application/json",
             )
         except Exception as e:
             return Response(
                 response=json_mod.dumps({
                     "ok": False,
                     "error": f"Upload proxy error: {str(e)}",
                 }),
                 status=500,
                 mimetype="application/json",
             )
