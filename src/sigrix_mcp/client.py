"""The HTTP clients under every tool: base URL, bearer token, version pins, error shape.

Two clients here, one per API; the user's library has its own, in ``library.py``. :class:`SigrixClient` talks to the seller API with
the seller's token; :class:`SigrixStoreClient` reads the public store API and
never holds the token. Each checks its own API's version and not the other's.

Configuration is two environment variables:

- ``SIGRIX_SELLER_TOKEN`` — the seller API token minted on
  ``/account/settings``. Only the seller tools need it. Never logged, never
  echoed.
- ``SIGRIX_BASE_URL`` — the platform to talk to. Optional; defaults to the
  production site. Set it to a staging host to try things out.
  Adding a free skill needs it to be the site's own public origin.

Errors are the platform's own words. A refused submit answers 422 with the
gate's ``missing`` labels; the client raises :class:`SigrixApiError` carrying
that message verbatim, so the model reading the tool result sees exactly the
sentence the publish wizard's rail would have shown — never a paraphrase
that could drift from the rule.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from . import SUPPORTED_API_VERSION, SUPPORTED_STORE_API_VERSION, __version__

DEFAULT_BASE_URL = "https://sigrix.io"
TOKEN_ENV = "SIGRIX_SELLER_TOKEN"  # noqa: S105 — the variable's name, not a value
BASE_URL_ENV = "SIGRIX_BASE_URL"

#: What a seller with no usable token is told, on stderr at start and by any
#: seller tool that is called. The second never repeats the value: the HTTP
#: library would, in its "Illegal header value" error.
TOKEN_MISSING = (
    f"{TOKEN_ENV} is not set. Mint a seller API token on your Sigrix account settings page, put it in the "
    f"MCP client's environment for this server, and restart the server."
)
TOKEN_MALFORMED = (
    f"{TOKEN_ENV} is set, but holds a character no token has, such as a line break. Copy the token again from "
    f"your Sigrix account settings page into the MCP client's environment for this server, and restart the server."
)

#: How much of an error body that is not the platform's JSON is relayed. A
#: proxy's HTML page says what it has to in its first lines.
MAX_RELAYED_TEXT = 500


#: What the model reads when the HTTP library fails. Never the library's own
#: text: it quotes a header it cannot send, and an answer it cannot read, which
#: may quote the request's ``Authorization`` back.
NOT_SENT = "The request could not be sent: the HTTP library refused to build it."
TIMED_OUT = "Sigrix did not answer in time."
NOT_REACHED = "The connection to Sigrix failed."
NOT_READABLE = "The answer to the request could not be read: it was not valid HTTP."

# For the same reason: httpx logs an answer's status line at INFO, and httpcore its headers at DEBUG.
for _library_log in ("httpx", "httpcore"):
    logging.getLogger(_library_log).setLevel(logging.WARNING)


class SigrixError(RuntimeError):
    """Base for everything this client raises."""


class SigrixConfigError(SigrixError):
    """The environment is missing something the client needs."""


class SigrixApiVersionError(SigrixError):
    """The platform serves an API version this release does not understand."""


@dataclass
class SigrixApiError(SigrixError):
    """A non-2xx answer, carrying the platform's own message."""

    status_code: int
    message: str
    code: str = ""
    detail: Any = None

    def __str__(self) -> str:  # pragma: no cover - formatting
        prefix = f"{self.code}: " if self.code else ""
        return f"Sigrix answered {self.status_code} — {prefix}{self.message}"


def _bounded(text: str) -> str:
    """``text``, cut at `MAX_RELAYED_TEXT` characters and saying so."""
    text = text.strip()
    if len(text) <= MAX_RELAYED_TEXT:
        return text
    return f"{text[:MAX_RELAYED_TEXT]}… (cut: the first {MAX_RELAYED_TEXT} of {len(text)} characters)"


def _message_from_detail(detail: Any, status_code: int) -> tuple[str, str]:
    """``(message, code)`` out of a FastAPI ``detail``, which is a string or a dict."""
    if isinstance(detail, str):
        return detail or f"HTTP {status_code}", ""
    if isinstance(detail, dict):
        message = str(detail.get("message") or detail.get("detail") or "")
        code = str(detail.get("code") or "")
        missing = detail.get("missing")
        if isinstance(missing, list) and missing and not message:
            message = "Missing: " + ", ".join(str(label) for label in missing)
        next_step = detail.get("request_role_change_url")
        if next_step:
            message = f"{message} Request the seller role at {next_step}."
        return message or f"HTTP {status_code}", code
    if isinstance(detail, list) and detail:
        # A 422 from request validation: one line per field.
        parts = []
        for entry in detail:
            if isinstance(entry, dict):
                location = ".".join(str(piece) for piece in entry.get("loc", []) if piece not in ("body", "query"))
                parts.append(f"{location}: {entry.get('msg', '')}".strip(": "))
        return "; ".join(parts) or f"HTTP {status_code}", "validation_error"
    return f"HTTP {status_code}", ""


def _base_url_from_env() -> str:
    return (os.getenv(BASE_URL_ENV) or DEFAULT_BASE_URL).strip()


class _PlatformClient:
    """What every client shares: one base URL, and errors in the platform's own words."""

    def __init__(
        self,
        *,
        base_url: str,
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={
                **(headers or {}),
                "Accept": "application/json",
                "User-Agent": f"sigrix-mcp/{__version__}",
            },
            timeout=timeout,
            transport=transport,
        )

    @property
    def base_url(self) -> str:
        return str(self._http.base_url)

    def _raise_for(self, response: httpx.Response) -> None:
        if response.is_success:
            return
        try:
            body = response.json()
        except ValueError:
            body = response.text
        raise self._refusal(response.status_code, body)

    @staticmethod
    def _refusal(status_code: int, body: Any) -> SigrixApiError:
        """The error for a refused request, out of its parsed JSON or its text."""
        # The platform answers an object with a ``detail``, relayed in full.
        # Anything else came from something in front of it.
        detail = body.get("detail") if isinstance(body, dict) else body
        if isinstance(body, str):
            detail = _bounded(body)
        message, code = _message_from_detail(detail, status_code)
        return SigrixApiError(status_code=status_code, message=message, code=code, detail=detail)

    def _send(self, method: str, path: str | httpx.URL, **kwargs: Any) -> httpx.Response:
        try:
            return self._http.request(method, path, **kwargs)
        except (httpx.LocalProtocolError, httpx.UnsupportedProtocol, httpx.InvalidURL):
            raise SigrixError(NOT_SENT) from None
        except httpx.TimeoutException:
            raise SigrixError(TIMED_OUT) from None
        except (httpx.NetworkError, httpx.ProxyError, OSError):
            raise SigrixError(NOT_REACHED) from None
        except (httpx.HTTPError, httpx.StreamError, ValueError):
            raise SigrixError(NOT_READABLE) from None

    def _request_json(
        self, method: str, path: str, *, json: Any = None, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        response = self._send(method, path, json=json, params=params)
        self._raise_for(response)
        body = response.json()
        return body if isinstance(body, dict) else {"result": body}

    def close(self) -> None:
        self._http.close()


class SigrixClient(_PlatformClient):
    """One session against the seller API, authenticated when there is a token.

    With no token, or one no header can carry, it sends no ``Authorization``
    header, which is enough for the one public route (``/api/categories``). A tool that needs the seller calls
    :meth:`require_token` first.
    """

    def __init__(
        self,
        *,
        base_url: str,
        token: str = "",
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        #: Why the seller tools cannot run, or ``""`` when they can.
        self.token_problem = ""
        if not token:
            self.token_problem = TOKEN_MISSING
        elif not (token.isascii() and token.isprintable()):
            self.token_problem = TOKEN_MALFORMED
        super().__init__(
            base_url=base_url,
            headers=None if self.token_problem else {"Authorization": f"Bearer {token}"},
            timeout=timeout,
            transport=transport,
        )
        self._api_version: str | None = None

    @classmethod
    def from_env(cls, *, transport: httpx.BaseTransport | None = None) -> SigrixClient:
        token = (os.getenv(TOKEN_ENV) or "").strip()
        return cls(base_url=_base_url_from_env(), token=token, transport=transport)

    def require_token(self) -> None:
        if self.token_problem:
            raise SigrixConfigError(self.token_problem)

    # -- the version pin -------------------------------------------------------

    def api_version(self) -> str:
        """The platform's ``api_version``, read once and cached for the session."""
        if self._api_version is None:
            body = self._json("GET", "/api/categories", check_version=False)
            self._api_version = str(body.get("api_version") or "")
        return self._api_version

    def ensure_supported(self) -> None:
        served = self.api_version()
        if served != SUPPORTED_API_VERSION:
            raise SigrixApiVersionError(
                f"{self.base_url} serves seller API version {served!r}; this sigrix-mcp release ({__version__}) "
                f"understands {SUPPORTED_API_VERSION!r}. Upgrade sigrix-mcp (or pin the matching release)."
            )

    # -- requests --------------------------------------------------------------

    def _json(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        check_version: bool = True,
    ) -> dict[str, Any]:
        if check_version:
            self.ensure_supported()
        return self._request_json(method, path, json=json, params=params)

    def get_json(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._json("GET", path, params=params)

    def post_json(self, path: str, *, json: Any = None) -> dict[str, Any]:
        return self._json("POST", path, json=json)

    def patch_json(self, path: str, *, json: Any = None) -> dict[str, Any]:
        return self._json("PATCH", path, json=json)

    def get_text(self, path: str) -> str:
        self.ensure_supported()
        response = self._send("GET", path, headers={"Accept": "text/markdown, */*"})
        self._raise_for(response)
        return response.text


class SigrixStoreClient(_PlatformClient):
    """One session against the public store API. It reads, and it holds no token to send."""

    INDEX = "/api/store/v1/"

    def __init__(self, *, base_url: str, timeout: float = 30.0, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__(base_url=base_url, timeout=timeout, transport=transport)
        self._index: dict[str, Any] | None = None

    @classmethod
    def from_env(cls, *, transport: httpx.BaseTransport | None = None) -> SigrixStoreClient:
        return cls(base_url=_base_url_from_env(), transport=transport)

    def index(self) -> dict[str, Any]:
        """The store API's own description of itself, read once and cached for the session."""
        if self._index is None:
            self._index = self._request_json("GET", self.INDEX)
        return self._index

    def ensure_supported(self) -> None:
        served = str(self.index().get("version") or "")
        if served != SUPPORTED_STORE_API_VERSION:
            raise SigrixApiVersionError(
                f"{self.base_url} serves store API version {served!r}; this sigrix-mcp release ({__version__}) "
                f"understands {SUPPORTED_STORE_API_VERSION!r}. Upgrade sigrix-mcp (or pin the matching release)."
            )

    def how_a_skill_is_got(self) -> str:
        """The store's own sentence, off the index: this package never words it."""
        return str(self.index().get("how_a_skill_is_got") or "")

    def get_json(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """``path`` is relative to the store API's index."""
        self.ensure_supported()
        return self._request_json("GET", self.INDEX + path, params=params)


__all__ = [
    "BASE_URL_ENV",
    "DEFAULT_BASE_URL",
    "SigrixApiError",
    "SigrixApiVersionError",
    "SigrixClient",
    "SigrixConfigError",
    "SigrixError",
    "SigrixStoreClient",
    "TOKEN_ENV",
    "TOKEN_MALFORMED",
    "TOKEN_MISSING",
]
