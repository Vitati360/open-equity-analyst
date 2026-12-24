"""Reads company data from the Vitati360 API. Standard library only."""
import gzip
import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://api.vitati360.com/proxy/external/v1"
KEY_ENV = "VITATI360_API_KEY"
KEY_FILE = Path.home() / ".config" / "vitati360" / "api-key"


class ApiError(Exception):
    """A message the user can act on."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the API key to another address, so none is followed."""

    def redirect_request(self, *_args):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _base():
    base = os.environ.get("VITATI360_API_BASE", DEFAULT_BASE).rstrip("/")
    parts = urllib.parse.urlsplit(base)
    if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
        raise ApiError("VITATI360_API_BASE must start with https://, so your API key is not sent in the open.")
    return base


def save_key(key):
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Created private from the start, never readable by others for a moment.
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key.strip() + "\n")
    os.chmod(KEY_FILE, 0o600)


def load_key():
    key = os.environ.get(KEY_ENV, "").strip()
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    if not key:
        raise ApiError(
            "No Vitati360 API key found. In your own terminal run "
            "`python3 analyst.py login`, or set " + KEY_ENV + "."
        )
    return key


def _refused():
    if os.environ.get(KEY_ENV, "").strip():
        text = "The API key in %s was not accepted. It is used before any saved key, so correct or unset it, then start Claude again." % KEY_ENV
    else:
        text = "The saved API key was not accepted. Run `python3 analyst.py login` again."
    if "VITATI360_API_BASE" in os.environ:
        text += " Requests go to VITATI360_API_BASE (%s), so the key must belong to that address." % _base()
    return text


def get(path, **params):
    base = _base()
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}, safe=",")
    request = urllib.request.Request(
        base + path + ("?" + query if query else ""),
        headers={
            "x-api-key": load_key(),
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "open-equity-analyst",
        },
    )
    try:
        with _OPENER.open(request, timeout=60) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return json.loads(body)
    except urllib.error.HTTPError as error:
        raise ApiError(
            {
                401: _refused(),
                403: "Your plan does not include this company or data.",
                404: "Company not found.",
                429: "Request limit reached for this API key. Try again later.",
            }.get(error.code, "The API answered with error %d." % error.code)
        ) from None
    except urllib.error.URLError as error:
        raise ApiError("Could not reach the API: %s" % error.reason) from None
    except (http.client.HTTPException, EOFError, json.JSONDecodeError):
        raise ApiError("The API sent an incomplete answer. Try again.") from None


def company_path(ticker, country):
    return "/company/%s/%s" % (
        urllib.parse.quote(country.lower(), safe=""),
        urllib.parse.quote(ticker.lower(), safe=""),
    )
