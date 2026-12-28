# Security Policy

This is a client that holds a credential and runs on your machine with your
privileges. That is the whole of its attack surface and it is worth naming
plainly.

## Reporting a vulnerability

**Do not open a public issue.**

Email **security@sigrix.io** with what you found and how to reproduce it. You
will get an acknowledgement within three working days and an assessment as
soon as we have one. [CONTRIBUTING.md](CONTRIBUTING.md) publishes the queues
everything else waits in; security reports jump all of them.

Redact your token before attaching anything.

## What this server holds

Two secrets, neither ever sent in the other's place.

**The seller API token** in `SIGRIX_SELLER_TOKEN`. It is
optional: the tools that read the public store work without it. The server
sends it only in the `Authorization` header of seller API requests to
`SIGRIX_BASE_URL`, never on a store API request, never logs it, and never
writes it to disk. A token holding a character no header can carry is refused
without being repeated. The token can create, edit and submit
the holder's own draft listings for review; it cannot approve or publish, and
it reaches no other route on the platform.

If a token leaks, revoke or regenerate it on the Sigrix account settings page.
The old token stops working on the next request.

**The sign-in for adding free skills**, once the user has approved one. The
token is kept in a file in the user's own configuration folder:
`~/.config/sigrix-mcp`, or `$XDG_CONFIG_HOME/sigrix-mcp`, on Linux and macOS,
and `%LOCALAPPDATA%\sigrix-mcp` on Windows. Held in memory only, it would be
lost at every restart, so the user would approve again each time and soon fill
the five signed-in agents an account may have. The file is created readable by
its owner only and moved into place whole. That mode means nothing on Windows,
where the file has the permissions of the user's own local application data
folder. On Linux and macOS, a folder or file that belongs to another user, or
that others can write to, is refused rather than used; the folders above it are
not checked. The limits: the token is not encrypted, so any program running as the
user can read it, as can an administrator or a backup of that folder; and every
MCP client that runs this server as that user shares the one sign-in, under the
name of the client that asked for it. What a stolen token can do is add free
skills to the user's library, ten a day, with an email to the user for each,
for at most 90 days. It is sent only to the site it came from, is never logged
and is never in an answer or an error, and the file is deleted when the site
refuses the token. If it cannot be deleted, such as in a read-only folder, the
user is told which file to delete, the running server does not send that token
again, and no new sign-in starts until the file can be replaced. If a token
cannot be saved after the user approved, it is kept in memory until the server
stops, and the answer says so. A process killed while it saves a token can leave a temporary file
with the same permissions beside it; a later sign-in removes it. To end it, sign the agent out on the
[Plugins page](https://sigrix.io/account/plugins); deleting the file alone
leaves the token valid. The device code, which the token is collected with, is
kept in memory only and never shown; the code the user types is a different one.

Known limits of that sign-in, accepted for this release:

- Two clients that finish a sign-in at the same moment can each get a token.
  The one saved last is used; the other stays valid, and listed on the Plugins
  page, until it is signed out there or runs out.
- A call the client cancels runs to its end, so it may still save the sign-in
  and add the skill.
- The network timeout is for each step of a request, so an answer that trickles
  in has no total limit.
- The sign-in addresses the site names when it refuses a token are used until
  the server restarts. They are only ever on the configured site.
- The client's name is shown on the approval page unless it looks like a web
  address. An address written so that no browser opens it, such as
  `evil[.]com`, is not caught.
- None of this has been run on Windows.

## What is in scope

- **Anything that moves either token somewhere it should not be.** A log line, an
  exception message, a file others can read, a retry that follows a redirect to
  another host, or a request built against a host other than the configured
  `SIGRIX_BASE_URL`.
- **The filesystem reach of `import_skill_md` and `export_skill_md`.** These
  take a path and read or write it — `import_skill_md` reads the file and
  sends its contents to the platform, `export_skill_md` writes to the path it
  is given. The path comes from the caller, which in normal use is a *model*
  deciding what to read. The MCP client's own approval prompt is the boundary
  there, and that is the designed arrangement rather than a defect. What *is*
  a finding: a way to make either tool touch a path the client did not show
  the user, or a way to reach one without the client getting the chance to
  ask.
- **The API version pins.** The seller tools refuse to run against a platform
  serving an `api_version` they do not know, and the store tools against a
  store API `version` they do not know. A way to make either proceed anyway,
  or to satisfy a check from something that is not the configured platform,
  is a finding.
- **Defects in the repository itself**: the CI workflows, the packaging, and
  the contents of the published wheel.

## What is not in scope

- **What a valid token is allowed to do.** The token's reach is the platform's
  decision, enforced server-side. If you think it reaches too far, that is a
  report about the platform — see below — not about this client.
- **Moderation outcomes.** Nothing this server submits goes live; a moderator
  decides. A listing you disagree with is not a vulnerability.
- **A model calling a tool you did not want called.** An MCP server executes
  what the client asks of it. Which calls to approve is the client's job and
  yours; this package cannot make that judgement from inside a tool
  implementation. A way to *bypass* the client's approval is in scope — see
  above.
- **Vulnerabilities in `mcp` or `httpx`.** Report those upstream. If one is
  reachable in a way this package makes worse — a default we chose, a guard we
  removed — that is in scope here; say so.

## Supported versions

| Version | Status |
|---|---|
| 0.5.x | Pre-release — supported |

This package is pre-1.0 and [VERSIONING.md](VERSIONING.md) says what that
means. There is no back-porting, because there is nothing to back-port to: a
finding lands on `main` and goes out in the next release.

## What to report to the platform instead

Anything about the seller API itself — what a token can reach, how a draft is
moderated — is the platform's, not this client's. Report it to the same
address; it will be routed.
