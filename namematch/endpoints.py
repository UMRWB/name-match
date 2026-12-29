"""Minimal JSON-over-HTTP client for the optional embedding and LLM servers."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request


class EndpointError(RuntimeError):
    """The configured server could not be reached or answered with an error."""


def post_json(url, body, api_key="", timeout=60, retries=2):
    """POST *body* as JSON and return the decoded answer; retries on 429, 5xx and connection failures."""
    if not url.startswith(("http://", "https://")):
        raise EndpointError(f"endpoint URL must start with http:// or https://, got {url!r}")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(url, json.dumps(body).encode("utf-8"), headers, method="POST")
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read()
            break
        except urllib.error.HTTPError as e:
            error, retry = EndpointError(f"HTTP {e.code} from {url}"), e.code == 429 or e.code >= 500
        except OSError as e:                    # URLError, timeouts, refused connections
            error, retry = EndpointError(f"cannot reach {url}: {getattr(e, 'reason', e)}"), True
        if not retry or attempt == retries:
            raise error
        time.sleep(0.5 * 2 ** attempt)
    try:
        return json.loads(payload)
    except ValueError:
        raise EndpointError(f"{url} did not return JSON") from None
