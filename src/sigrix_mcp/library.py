"""Adding a free skill to the user's Sigrix library, and the sign-in that needs.

The user approves once, on the site, by typing a code this package only shows
them (the OAuth device flow). What comes back is a token that can add free
skills and nothing else. It is not the seller token, and neither client ever
holds the other's.

Two secrets pass through here, and neither may reach an answer, an error or a
log line: the token, and the device code, which is what the token is collected
with. `SigrixLibraryClient._ask` takes both out of a response before anything
else reads it.

The token is kept in a file only its user can read (:class:`SignInFile`). The
device code is kept in memory: a restart while an approval is pending means a
new code, and nothing is left on disk by a sign-in nobody finished.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .client import SigrixApiError, SigrixConfigError, SigrixError, _base_url_from_env, _PlatformClient

CLIENT_ID = "sigrix-agent"
SCOPE = "library:add_free"
GRANT_TYPE = "urn:ietf:params:oauth:grant-type:device_code"
#: The one shape of a 401's `agent_sign_in` this release reads. The site raises
#: the number when a field is removed or renamed.
AGENT_SIGN_IN_VERSION = 1
CODE_ENDPOINT = "/api/device/code"
TOKEN_ENDPOINT = "/api/device/token"  # noqa: S105 - a route, not a value

#: The longest one call waits, in seconds, for another call's turn and its own
#: together. The site names the pause between two checks (`interval`, usually a
#: few seconds); a call whose turn is further off than this answers at once.
MAX_WAIT = 10.0

#: RFC 8628's own numbers, for an answer that leaves them out.
DEFAULT_INTERVAL = 5.0
SLOW_DOWN_STEP = 5.0

#: The most AI apps whose install lines one answer relays.
MAX_APPS = 20

PACKAGE_NAME = "sigrix-mcp"
MAX_DEVICE_NAME = 60

APPROVAL_NEEDED = (
    "Adding a skill needs the user's approval, once. Ask the user to open {address}, sign in to Sigrix and type "
    "the code {code} there themselves. The page shows what this agent may do before they approve.{lifetime} "
    "Once they have approved, call this tool again to add the skill."
)
APPROVAL_PENDING = (
    "The user has not approved yet, so nothing was added. They open {address}, sign in to Sigrix and type the code "
    "{code} there themselves. Once they have approved, call this tool again{later}."
)
#: The site answers the same way when the user says no and when their account
#: cannot sign an agent in, and tells the two apart only in its own words.
APPROVAL_DENIED = (
    "The sign-in was not approved, so nothing was added.{site_says} Calling this tool again starts a new sign-in."
)
APPROVAL_EXPIRED = (
    "The code ran out before it was approved, so nothing was added. Calling this tool again starts a new sign-in."
)
SIGNED_OUT = (
    "Sigrix no longer accepts this agent's sign-in: the user signed it out, or it ran out. Nothing was added, and "
    "the saved sign-in was removed. Calling this tool again starts a new sign-in."
)
ADDED = (
    "The skill was added to the user's Sigrix library. It is not installed: `install` is the site's own text on "
    "what the user does next."
)
ALREADY_HELD = (
    "The skill was already in the user's Sigrix library, so nothing changed. `install` is the site's own text on "
    "how the user installs it."
)
PAID = "An agent cannot buy a skill. The user can buy it on its page"
BUSY = "Another call is still working on the sign-in. Nothing was added; call this tool again."
NOT_SAVED = (
    "The user approved, but the sign-in could not be saved to {path} ({reason}), so nothing was added. The user can "
    "sign this agent out on the Plugins page of their Sigrix account. Calling this tool again starts a new sign-in."
)
CANNOT_SAVE = "A sign-in could not be saved to {path} ({reason}), so none was started and nothing was added."


# ---------------------------------------------------------------------------
# Where the token is kept
# ---------------------------------------------------------------------------


def config_dir() -> Path:
    """This package's folder in the user's own configuration directory."""
    if sys.platform == "win32":
        # Local rather than roaming, so the token is not copied to other machines.
        named, fallback = os.getenv("LOCALAPPDATA"), ("AppData", "Local")
    else:
        named, fallback = os.getenv("XDG_CONFIG_HOME"), (".config",)
    # The XDG specification says to ignore a relative path.
    if named and Path(named).is_absolute():
        return Path(named) / PACKAGE_NAME
    try:
        return Path.home().joinpath(*fallback, PACKAGE_NAME)
    except RuntimeError:
        raise SigrixConfigError("There is no home directory to keep a Sigrix sign-in in.") from None


def _sendable(token: Any) -> bool:
    """Whether ``token`` is a string a header can carry."""
    return isinstance(token, str) and bool(token) and token.isascii() and token.isprintable() and " " not in token


class SignInFile:
    """One site's token, in one file only its user can read.

    A file per site, with the site written inside it too: a token is only ever
    sent to the origin it came from, whatever ``SIGRIX_BASE_URL`` says later.
    It is read afresh at every call, so a sign-in made or ended by another
    client on this machine counts here at once.
    """

    def __init__(self, origin: str, directory: Path | None = None) -> None:
        self._origin = origin
        self._directory = directory

    @property
    def path(self) -> Path:
        name = re.sub(r"[^A-Za-z0-9.]+", "-", self._origin)
        return (self._directory or config_dir()) / f"sign-in-{name}.json"

    def read(self) -> str | None:
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, NotADirectoryError, ValueError):
            return None
        if not isinstance(saved, dict) or saved.get("origin") != self._origin:
            return None
        token = saved.get("access_token")
        return token if _sendable(token) else None

    def _write_beside(self, text: str) -> str:
        """``text`` in a new file next to :attr:`path`. ``mkstemp`` creates it 0600, so it is never readable wider."""
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix=".sign-in-", dir=self.path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            os.unlink(name)
            raise
        return name

    def check_writable(self) -> None:
        """Raise ``OSError`` now, rather than after the user approved a token handed over only once."""
        os.unlink(self._write_beside(""))

    def write(self, token: str) -> None:
        name = self._write_beside(json.dumps({"origin": self._origin, "access_token": token}))
        try:
            os.replace(name, self.path)
        except BaseException:
            os.unlink(name)
            raise

    def forget(self, token: str) -> None:
        """Remove ``token``, and leave a newer one another client saved meanwhile."""
        if self.read() == token:
            with contextlib.suppress(FileNotFoundError):
                self.path.unlink()


# ---------------------------------------------------------------------------
# What the site is told, and what is read from it
# ---------------------------------------------------------------------------

#: A scheme, or a dot between a character and two letters: ``evil.com``, not ``v1.2``.
#: The second dot is the ideographic full stop, which a browser reads as one.
_LOOKS_LIKE_AN_ADDRESS = re.compile(r"://|www[.\u3002]|\w[.\u3002][^\W\d_]{2}", re.IGNORECASE)


def device_name(client_name: str | None) -> str:
    """The connected client's name as the approval page may show it, or this package's.

    The site takes plain text on one line, at most 60 characters.
    """
    name = " ".join(unicodedata.normalize("NFKC", client_name or "").split())
    name = "".join(character for character in name if character.isprintable())
    if _LOOKS_LIKE_AN_ADDRESS.search(name):
        return PACKAGE_NAME
    return name[:MAX_DEVICE_NAME].strip() or PACKAGE_NAME


def _seconds(value: Any) -> float | None:
    """A positive number of seconds, from a JSON number or a header, or ``None``."""
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}", value.strip()):
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 < value < 1e9:
        return None
    return float(value)


def _in_words(seconds: float) -> str:
    for size, unit in ((3600, "hours"), (60, "minutes")):
        if seconds >= 2 * size:
            return f"about {round(seconds / size)} {unit}"
    return f"{max(1, round(seconds))} seconds"


def _shown(value: Any) -> str:
    """``value`` when it is one printable line, for a sentence the user is given; ``""`` otherwise."""
    return value if isinstance(value, str) and value.isprintable() else ""


def _install(given: Any) -> dict[str, Any]:
    """The site's install block, down to the fields this release knows.

    ``apps`` is there only when the site sends a list: each app's name and its
    own lines, without any entry that is not that shape.
    """
    given = given if isinstance(given, dict) else {}
    install = {name: given.get(name) for name in ("message", "commands", "setup_url")}
    if isinstance(given.get("apps"), list):
        apps = [
            {"name": app["name"], "commands": app["commands"]}
            for app in given["apps"]
            if isinstance(app, dict)
            and _shown(app.get("name")).strip()
            and isinstance(app.get("commands"), list)
            and all(isinstance(line, str) for line in app["commands"])
        ]
        install["apps"] = apps[:MAX_APPS]
    return install


@dataclass
class _Reply:
    status: int
    body: Any
    retry_after: float | None

    @property
    def fields(self) -> dict[str, Any]:
        return self.body if isinstance(self.body, dict) else {}

    @property
    def detail(self) -> dict[str, Any]:
        detail = self.fields.get("detail")
        return detail if isinstance(detail, dict) else {}


@dataclass
class _Pending:
    """One sign-in waiting for the user."""

    device_code: str = field(repr=False)
    user_code: str
    address: str
    interval: float
    next_check: float


class SigrixLibraryClient(_PlatformClient):
    """The user's library, on the sign-in the user approved. It never holds the seller token."""

    def __init__(
        self,
        *,
        base_url: str,
        directory: Path | None = None,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(base_url=base_url, timeout=timeout, transport=transport)
        self.sign_in_file = SignInFile(self._origin(self._http.base_url), directory)
        self._clock = clock
        self._sleep = sleep
        self._pending: _Pending | None = None
        self._endpoints: tuple[str | httpx.URL, str | httpx.URL] = (CODE_ENDPOINT, TOKEN_ENDPOINT)
        #: Held through a sign-in step. Tools run in threads, and a client may call several at once.
        self._signing_in = threading.Lock()

    @classmethod
    def from_env(cls, *, transport: httpx.BaseTransport | None = None) -> SigrixLibraryClient:
        return cls(base_url=_base_url_from_env(), transport=transport)

    @staticmethod
    def _origin(url: httpx.URL) -> str:
        return f"{url.scheme}://{url.netloc.decode('ascii')}"

    # -- requests --------------------------------------------------------------

    def _ask(self, path: str | httpx.URL, *, secret: str = "", **kwargs: Any) -> _Reply:
        """POST, and read the answer with ``secret`` taken out of it.

        A proxy's error page can quote the request it refused, and that page is
        relayed to the model.
        """
        response = self._send("POST", path, **kwargs)
        text = response.text.replace(secret, "(removed)") if secret else response.text
        try:
            body = json.loads(text)
        except ValueError:
            body = text
        return _Reply(response.status_code, body, _seconds(response.headers.get("Retry-After")))

    def _refused(self, reply: _Reply, *more: str) -> SigrixApiError:
        """The site's own words, then ``more``, then how long it asked to be left alone."""
        error = self._refusal(reply.status, reply.body)
        if reply.fields.get("error"):  # OAuth's shape
            error.code = str(reply.fields["error"])
            error.message = str(reply.fields.get("error_description") or error.message)
        said = [error.message, *more]
        if reply.retry_after:
            said.append(f"Try again in {_in_words(reply.retry_after)}.")
        error.message = " ".join(said)
        return error

    # -- the tool --------------------------------------------------------------

    def add_free(self, skill_id: str, client_name: str | None = None) -> dict[str, Any]:
        """Add the skill, or answer what the user has to do first. ``skill_id`` is one plain segment."""
        token = self.sign_in_file.read()
        if token is None:
            step = self._sign_in(client_name)
            if isinstance(step, dict):
                return step
            token = step
        return self._add(skill_id, token)

    def _add(self, skill_id: str, token: str) -> dict[str, Any]:
        reply = self._ask(f"/api/library/skill/{skill_id}", secret=token, headers={"Authorization": f"Bearer {token}"})
        # The site puts `agent_sign_in` into every 401 of its own. One without it came
        # from something in front of the site, and says nothing about the token.
        if reply.status == 401 and "agent_sign_in" in reply.detail:
            self._learn_endpoints(reply.detail.get("agent_sign_in"))
            self.sign_in_file.forget(token)
            return {"status": "signed_out", "message": SIGNED_OUT}
        if reply.status == 402:
            page = _shown(reply.detail.get("page"))
            raise self._refused(reply, f"{PAID}: {page}" if page else f"{PAID}.")
        if not 200 <= reply.status < 300:
            raise self._refused(reply)
        added = reply.fields.get("added")
        if not isinstance(added, bool):
            raise SigrixError("Sigrix's answer does not say whether the skill was added. Calling again is safe.")
        skill = reply.fields.get("skill")
        skill = skill if isinstance(skill, dict) else {}
        return {
            "status": "added" if added else "already_in_library",
            "message": ADDED if added else ALREADY_HELD,
            "skill": {name: skill.get(name) for name in ("name", "page")},
            "install": _install(reply.fields.get("install")),
        }

    # -- the sign-in -----------------------------------------------------------

    def _learn_endpoints(self, offered: Any) -> None:
        """Take the sign-in addresses a 401 names, if both are on this site: a device code goes nowhere else."""
        if not isinstance(offered, dict):
            return
        version = offered.get("version")
        if isinstance(version, bool) or version != AGENT_SIGN_IN_VERSION:
            return
        code = self._own(offered.get("device_authorization_endpoint"))
        token = self._own(offered.get("token_endpoint"))
        if code and token:
            self._endpoints = (code, token)

    def _own(self, address: Any) -> httpx.URL | None:
        try:
            url = httpx.URL(address)
        except (httpx.InvalidURL, TypeError):
            return None
        return url if not url.userinfo and self._origin(url) == self._origin(self._http.base_url) else None

    def _sign_in(self, client_name: str | None) -> str | dict[str, Any]:
        """One step of the sign-in: the token, or what to tell the user."""
        deadline = self._clock() + MAX_WAIT
        if not self._signing_in.acquire(timeout=MAX_WAIT):
            raise SigrixError(BUSY)
        try:
            # Another call, or another client, may have finished it meanwhile.
            token = self.sign_in_file.read()
            if token is not None:
                self._pending = None
                return token
            if self._pending is None:
                return self._start(client_name)
            return self._check(self._pending, deadline)
        finally:
            self._signing_in.release()

    def _start(self, client_name: str | None) -> dict[str, Any]:
        try:
            self.sign_in_file.check_writable()
        except OSError as exc:
            raise SigrixError(CANNOT_SAVE.format(path=self.sign_in_file.path, reason=exc.strerror)) from exc
        reply = self._ask(
            self._endpoints[0],
            data={"client_id": CLIENT_ID, "scope": SCOPE, "device_name": device_name(client_name)},
        )
        if not 200 <= reply.status < 300:
            raise self._refused(reply)
        device_code = reply.fields.get("device_code")
        user_code, address = _shown(reply.fields.get("user_code")), _shown(reply.fields.get("verification_uri"))
        if not (isinstance(device_code, str) and device_code and user_code and address):
            raise SigrixError("Sigrix answered the sign-in without a code or an address, so none was started.")
        interval = _seconds(reply.fields.get("interval")) or DEFAULT_INTERVAL
        self._pending = _Pending(device_code, user_code, address, interval, self._clock() + interval)
        expires_in = _seconds(reply.fields.get("expires_in"))
        lifetime = f" The code works for {_in_words(expires_in)}." if expires_in else ""
        return {
            "status": "approval_needed",
            "message": APPROVAL_NEEDED.format(address=address, code=user_code, lifetime=lifetime),
            "verification_uri": address,
            "user_code": user_code,
        }

    def _still_pending(self, pending: _Pending) -> dict[str, Any]:
        wait = pending.next_check - self._clock()
        later = f", no sooner than {_in_words(wait)} from now" if wait > MAX_WAIT else ""
        return {
            "status": "approval_pending",
            "message": APPROVAL_PENDING.format(address=pending.address, code=pending.user_code, later=later),
            "verification_uri": pending.address,
            "user_code": pending.user_code,
        }

    def _check(self, pending: _Pending, deadline: float) -> str | dict[str, Any]:
        """Ask once whether the user approved, when the site's interval allows it before ``deadline``."""
        if pending.next_check > deadline:
            return self._still_pending(pending)
        wait = pending.next_check - self._clock()
        if wait > 0:
            self._sleep(wait)
        # Before asking, so a request that fails is not repeated sooner either.
        pending.next_check = self._clock() + pending.interval
        reply = self._ask(
            self._endpoints[1],
            secret=pending.device_code,
            data={"grant_type": GRANT_TYPE, "device_code": pending.device_code, "client_id": CLIENT_ID},
        )
        error = reply.fields.get("error")
        if 200 <= reply.status < 300:
            self._pending = None
            return self._keep(reply.fields.get("access_token"))
        if error == "authorization_pending":
            return self._still_pending(pending)
        if error == "slow_down" or reply.status == 429:
            pending.interval = max(pending.interval + SLOW_DOWN_STEP, reply.retry_after or 0.0)
            pending.next_check = self._clock() + pending.interval
            return self._still_pending(pending)
        if not 400 <= reply.status < 500:
            raise self._refused(reply, "The sign-in is still open; call this tool again later.")
        # Any other refusal is final: kept, this sign-in would refuse every later call.
        self._pending = None
        if error == "access_denied":
            said = _shown(reply.fields.get("error_description")).strip()
            site_says = f' Sigrix\'s own words: "{said}"' if said else ""
            return {"status": "approval_denied", "message": APPROVAL_DENIED.format(site_says=site_says)}
        if error == "expired_token":
            return {"status": "approval_expired", "message": APPROVAL_EXPIRED}
        raise self._refused(reply, "Calling this tool again starts a new sign-in.")

    def _keep(self, token: Any) -> str:
        if not _sendable(token):
            raise SigrixError(
                "Sigrix answered the approval without a usable sign-in, so nothing was added. "
                "Calling this tool again starts a new sign-in."
            )
        try:
            self.sign_in_file.write(token)
        except OSError as exc:
            raise SigrixError(NOT_SAVED.format(path=self.sign_in_file.path, reason=exc.strerror)) from exc
        return str(token)


__all__ = ["MAX_WAIT", "SigrixLibraryClient", "SignInFile", "config_dir", "device_name"]
