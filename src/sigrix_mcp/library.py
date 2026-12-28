"""Adding a free skill to the user's Sigrix library, and the sign-in that needs.

The user approves once, on the site, by typing a code this package only shows
them (the OAuth device flow). What comes back is a token that can add free
skills and nothing else. It is not the seller token, and neither client ever
holds the other's.

Two secrets pass through here, and neither may reach an answer, an error or a
log line: the token, and the device code, which is what the token is collected
with. `SigrixLibraryClient._ask` takes the one a request carried out of the
answer to it, before anything else reads that answer.

The token is kept in a file only its user can read (:class:`SignInFile`). The
device code is kept in memory: a restart while an approval is pending means a
new code, and nothing is left on disk by a sign-in nobody finished.
"""

from __future__ import annotations

import contextlib
import html
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus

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
#: together. The request it then sends comes on top, under the client's timeout. The site names the pause between two checks (`interval`, usually a
#: few seconds); a call whose turn is further off than this answers at once.
MAX_WAIT = 10.0

#: RFC 8628's own numbers, for an answer that leaves them out.
DEFAULT_INTERVAL = 5.0
SLOW_DOWN_STEP = 5.0
DEFAULT_LIFETIME = 900.0

#: The longest pause a ``Retry-After`` is given, in seconds. It counts for the
#: next request only, not for the interval after it.
MAX_PAUSE = 300.0

#: The refusals that end a sign-in. Any other answer to a check may come from
#: something in front of the site, and the user may already have approved.
FINAL_ERRORS = frozenset(
    {"access_denied", "expired_token", "invalid_client", "invalid_grant", "invalid_request", "unsupported_grant_type"}
)

#: The most one answer relays: AI apps, lines for one, and characters in a name, a line and the message.
MAX_APPS = 20
MAX_LINES = 20
MAX_NAME = 200
MAX_LINE = 1000
MAX_MESSAGE = 4000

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
APPROVAL_EXPIRED = "The code ran out before the sign-in was finished, so nothing was added. Calling this tool again starts a new sign-in."
SIGNED_OUT = (
    "Sigrix no longer accepts this agent's sign-in: the user signed it out, or it ran out. Nothing was added, and "
    "the saved sign-in was removed. Calling this tool again starts a new sign-in."
)
SIGNED_OUT_NOT_REMOVED = (
    "Sigrix no longer accepts this agent's sign-in: the user signed it out, or it ran out. Nothing was added. The "
    "saved sign-in could not be removed ({reason}); the user can delete the file {path}. Calling this tool again "
    "starts a new sign-in."
)
STILL_OPEN = "The sign-in is still open; call this tool again later."
NOT_THE_SITES = f"The answer to the check was not one Sigrix gives, so nothing was added. {STILL_OPEN}"
PAUSED = (
    "Sigrix asked for a pause before another sign-in is started, so none was. Nothing was added. Try again in {wait}."
)
NOT_PRIVATE = (
    "Nothing was added: {path}, where the sign-in is kept, belongs to another user of this computer, can be written "
    "by others, or is not a plain file. Only the user should own it and be able to write to it."
)
ADDED = (
    "The skill was added to the user's Sigrix library. It is not installed: `install` is the site's own text on "
    "what the user does next."
)
ALREADY_HELD = (
    "The skill was already in the user's Sigrix library, so nothing changed. `install` is the site's own text on "
    "how the user installs it."
)
LEFT_OUT = (
    " Parts of the site's answer left out here, because they were not short plain text: {count}. The skill's page has "
    "the install steps."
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
        home = Path.home()
    except RuntimeError:
        home = Path()
    # A relative one would put the token under the working directory, which may be a repository.
    if not home.is_absolute():
        raise SigrixConfigError("There is no home directory to keep a Sigrix sign-in in.")
    return home.joinpath(*fallback, PACKAGE_NAME)


def _sendable(token: Any) -> bool:
    """Whether ``token`` is a string a header can carry."""
    return isinstance(token, str) and bool(token) and token.isascii() and token.isprintable() and " " not in token


def _check_private(status: os.stat_result, path: Path) -> None:
    """Refuse what another user could have put there: they would get the skills, or choose whose token is used."""
    if sys.platform == "win32":  # Its permissions are not in the mode; the folder's own apply.
        return
    if status.st_uid != os.geteuid() or status.st_mode & 0o022:
        raise SigrixError(NOT_PRIVATE.format(path=path))


#: A temporary file older than this, in seconds, was left by a process that was killed.
STALE_AFTER = 60.0

#: On Windows a file cannot be replaced while another process reads it, which takes a moment.
REPLACE_TRIES = 5
REPLACE_PAUSE = 0.1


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
        #: Tokens the site refused. One whose file cannot be removed is still not sent again.
        self._refused: set[str] = set()

    @property
    def path(self) -> Path:
        name = re.sub(r"[^A-Za-z0-9.]+", "-", self._origin)
        return (self._directory or config_dir()) / f"sign-in-{name}.json"

    def read(self) -> str | None:
        token = self._saved()
        return None if token in self._refused else token

    def _saved(self) -> str | None:
        path = self.path
        try:
            _check_private(path.parent.stat(), path.parent)
            # Not blocking, or a pipe put at the path would hold the call for ever.
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        except (FileNotFoundError, NotADirectoryError):
            return None
        try:
            status = os.fstat(descriptor)
            if not stat.S_ISREG(status.st_mode):
                raise SigrixError(NOT_PRIVATE.format(path=path))
            _check_private(status, path)
        except BaseException:
            os.close(descriptor)
            raise
        with os.fdopen(descriptor, encoding="utf-8") as handle:
            try:
                saved = json.loads(handle.read())
            except (ValueError, RecursionError):
                return None
        if not isinstance(saved, dict) or saved.get("origin") != self._origin:
            return None
        token = saved.get("access_token")
        return token if _sendable(token) else None

    def _write_beside(self, text: str) -> str:
        """``text`` in a new file next to :attr:`path`. ``mkstemp`` creates it 0600, so it is never readable wider."""
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _check_private(self.path.parent.stat(), self.path.parent)
        self._sweep()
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

    def _sweep(self) -> None:
        """Remove what a process killed between writing and moving left behind: it may hold a working token."""
        for left in self.path.parent.glob(".sign-in-*"):
            with contextlib.suppress(OSError):
                if time.time() - left.stat().st_mtime > STALE_AFTER:
                    left.unlink()

    def check_writable(self) -> None:
        """Raise ``OSError`` now, rather than after the user approved a token handed over only once."""
        os.unlink(self._write_beside(""))

    def write(self, token: str) -> None:
        name = self._write_beside(json.dumps({"origin": self._origin, "access_token": token}))
        try:
            for tries_left in reversed(range(REPLACE_TRIES)):
                try:
                    os.replace(name, self.path)
                    break
                except PermissionError:
                    if not tries_left:
                        raise
                    time.sleep(REPLACE_PAUSE)
        except BaseException:
            os.unlink(name)
            raise

    def forget(self, token: str) -> None:
        """Remove ``token``, and leave a newer one another client saved meanwhile.

        Raises ``OSError`` when the file cannot be removed; the token is not read from it again either way.
        """
        self._refused.add(token)
        if self._saved() == token:
            with contextlib.suppress(FileNotFoundError):
                self.path.unlink()


# ---------------------------------------------------------------------------
# What the site is told, and what is read from it
# ---------------------------------------------------------------------------

#: A scheme, a dot between a character and two letters (``evil.com``, not ``v1.2``),
#: four numbers with dots, or a port.
#: The second dot is the ideographic full stop, which a browser reads as one.
_LOOKS_LIKE_AN_ADDRESS = re.compile(
    r"://|www[.\u3002]|\w[.\u3002][^\W\d_]{2}|\d+(?:[.\u3002]\d+){3}|\w:\d", re.IGNORECASE
)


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


class _Relayed:
    """What the answer to an add shows of the site's, and a count of what it does not.

    The user may paste an install line, so each has to be what it looks like:
    one printable line, with no escape sequence and no character that turns the
    text around. What is not, or is too long, is left out whole: half a command
    is another command.
    """

    def __init__(self) -> None:
        self.left_out = 0

    def _unless_bad(self, value: Any, good: bool) -> Any:
        if value is None or good:
            return value
        self.left_out += 1
        return None

    def line(self, value: Any, limit: int = MAX_LINE) -> Any:
        return self._unless_bad(value, _is_line(value, limit))

    def lines(self, value: Any) -> Any:
        return self._unless_bad(value, _are_lines(value))

    def message(self, value: Any) -> Any:
        """Prose, not to be pasted, so it may have line breaks. Nothing else in it may be unprintable."""
        good = isinstance(value, str) and len(value) <= MAX_MESSAGE
        return self._unless_bad(value, good and all(part.isprintable() for part in re.split(r"\r?\n", value)))

    def apps(self, given: list[Any]) -> list[dict[str, Any]]:
        """Each app's name and its own lines, and nothing else of an entry."""
        good = [
            {"name": app["name"], "commands": app["commands"]}
            for app in given
            if isinstance(app, dict)
            and _is_line(app.get("name"), MAX_NAME)
            and app["name"].strip()
            and _are_lines(app.get("commands"))
        ][:MAX_APPS]
        self.left_out += len(given) - len(good)
        return good

    def install(self, given: Any) -> dict[str, Any]:
        """The fields this release knows. ``apps`` is there only when the site sends a list."""
        given = given if isinstance(given, dict) else {}
        install = {
            "message": self.message(given.get("message")),
            "commands": self.lines(given.get("commands")),
            "setup_url": self.line(given.get("setup_url")),
        }
        apps = given.get("apps")
        if isinstance(apps, list):
            install["apps"] = self.apps(apps)
        else:
            self._unless_bad(apps, False)
        return install


def _is_line(value: Any, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit and value.isprintable()


def _are_lines(value: Any) -> bool:
    return isinstance(value, list) and len(value) <= MAX_LINES and all(_is_line(line, MAX_LINE) for line in value)


#: What a code for the user to type looks like. It goes into a sentence of this package's own.
_USER_CODE = re.compile(r"[A-Za-z0-9-]{1,32}")


def _without(secret: str, value: Any) -> Any:
    """``value`` with ``secret`` taken out, also as JSON, a form, an address or HTML would write it."""
    escaped = json.dumps(secret)[1:-1]
    forms = {secret, escaped, escaped.replace("/", "\\/"), quote(secret), quote(secret, safe=""), quote_plus(secret)}
    forms.add(html.escape(secret))
    # The longest first, so no form leaves the rest of another behind. Any case: %2F is also %2f.
    pattern = re.compile("|".join(re.escape(form) for form in sorted(forms, key=len, reverse=True)), re.IGNORECASE)

    def clean(part: Any) -> Any:
        if isinstance(part, str):
            return pattern.sub("(removed)", part)
        if isinstance(part, list):
            return [clean(item) for item in part]
        if isinstance(part, dict):
            return {clean(name): clean(item) for name, item in part.items()}
        return part

    return clean(value)


def _own_authorization(request: httpx.Request) -> httpx.Request:
    """Leave the request as built: the HTTP library would put a base URL's user name in our token's place."""
    return request


@dataclass
class _Reply:
    status: int
    body: Any = field(repr=False)  # An approval's holds the token.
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
    expires_at: float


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
        #: When the site takes another request for a code, after it asked for a pause.
        self._next_start = 0.0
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
        response = self._send("POST", path, auth=_own_authorization, **kwargs)
        body: Any
        try:
            body = json.loads(response.text)
        except ValueError:
            body = response.text
        except RecursionError:
            body = ""
        if secret:
            try:
                body = _without(secret, body)
            except RecursionError:
                body = ""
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
            try:
                self.sign_in_file.forget(token)
            except OSError as exc:
                message = SIGNED_OUT_NOT_REMOVED.format(path=self.sign_in_file.path, reason=exc.strerror)
                return {"status": "signed_out", "message": message}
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
        relayed = _Relayed()
        shown = {
            "skill": {"name": relayed.line(skill.get("name"), MAX_NAME), "page": relayed.line(skill.get("page"))},
            "install": relayed.install(reply.fields.get("install")),
        }
        left_out = LEFT_OUT.format(count=relayed.left_out) if relayed.left_out else ""
        return {
            "status": "added" if added else "already_in_library",
            "message": (ADDED if added else ALREADY_HELD) + left_out,
            **shown,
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
        pause = self._next_start - self._clock()
        if pause > 0:
            raise SigrixError(PAUSED.format(wait=_in_words(pause)))
        try:
            self.sign_in_file.check_writable()
        except OSError as exc:
            raise SigrixError(CANNOT_SAVE.format(path=self.sign_in_file.path, reason=exc.strerror)) from exc
        reply = self._ask(
            self._endpoints[0],
            data={"client_id": CLIENT_ID, "scope": SCOPE, "device_name": device_name(client_name)},
        )
        if not 200 <= reply.status < 300:
            self._next_start = self._clock() + min(reply.retry_after or 0.0, MAX_PAUSE)
            raise self._refused(reply)
        device_code, user_code = reply.fields.get("device_code"), _shown(reply.fields.get("user_code"))
        # The user signs in there, so it is held to the site as the endpoints are.
        page = self._own(reply.fields.get("verification_uri"))
        if not (isinstance(device_code, str) and device_code and _USER_CODE.fullmatch(user_code) and page):
            raise SigrixError(
                "Sigrix answered the sign-in without a usable code, or without an address on its own site to type "
                "it at, so none was started."
            )
        address = str(page)
        interval = _seconds(reply.fields.get("interval")) or DEFAULT_INTERVAL
        expires_in = _seconds(reply.fields.get("expires_in"))
        now = self._clock()
        self._pending = _Pending(
            device_code, user_code, address, interval, now + interval, now + (expires_in or DEFAULT_LIFETIME)
        )
        lifetime = f" The code works for {_in_words(expires_in)}." if expires_in else ""
        return {
            "status": "approval_needed",
            "message": APPROVAL_NEEDED.format(address=address, code=user_code, lifetime=lifetime),
            "verification_uri": address,
            "user_code": user_code,
        }

    def _still_pending(self, pending: _Pending) -> dict[str, Any]:
        """What the user has to do, unless the code will be dead at the next check: then it is of no more use."""
        if max(pending.next_check, self._clock()) >= pending.expires_at:
            self._pending = None
            return {"status": "approval_expired", "message": APPROVAL_EXPIRED}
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
        now = self._clock()
        if pending.next_check > deadline or max(pending.next_check, now) >= pending.expires_at:
            return self._still_pending(pending)
        if pending.next_check > now:
            self._sleep(pending.next_check - now)
            # Another client may have finished its own sign-in meanwhile, and a second one takes a second place.
            token = self.sign_in_file.read()
            if token is not None:
                self._pending = None
                return token
        # Before asking, so a request that fails is not repeated sooner either.
        pending.next_check = self._clock() + pending.interval
        reply = self._ask(
            self._endpoints[1],
            secret=pending.device_code,
            data={"grant_type": GRANT_TYPE, "device_code": pending.device_code, "client_id": CLIENT_ID},
        )
        error = reply.fields.get("error")
        if 200 <= reply.status < 300:
            token = reply.fields.get("access_token")
            if not _sendable(token):
                raise SigrixError(NOT_THE_SITES)
            self._pending = None
            return self._keep(str(token))
        if error == "authorization_pending":
            return self._still_pending(pending)
        if error == "slow_down" or reply.status == 429:
            pending.interval += SLOW_DOWN_STEP
            pause = min(reply.retry_after or 0.0, MAX_PAUSE)
            pending.next_check = self._clock() + max(pending.interval, pause)
            return self._still_pending(pending)
        if not (400 <= reply.status < 500 and isinstance(error, str) and error in FINAL_ERRORS):
            raise self._refused(reply, STILL_OPEN)
        self._pending = None
        if error == "access_denied":
            said = _shown(reply.fields.get("error_description")).strip()
            site_says = f' Sigrix\'s own words: "{said}"' if said else ""
            return {"status": "approval_denied", "message": APPROVAL_DENIED.format(site_says=site_says)}
        if error == "expired_token":
            return {"status": "approval_expired", "message": APPROVAL_EXPIRED}
        raise self._refused(reply, "Calling this tool again starts a new sign-in.")

    def _keep(self, token: str) -> str:
        try:
            self.sign_in_file.write(token)
        except OSError as exc:
            raise SigrixError(NOT_SAVED.format(path=self.sign_in_file.path, reason=exc.strerror)) from exc
        return token


__all__ = ["MAX_WAIT", "SigrixLibraryClient", "SignInFile", "config_dir", "device_name"]
