"""``sigrix-mcp`` / ``python -m sigrix_mcp``: run the server over stdio.

The MCP client spawns this process and talks JSON-RPC over its stdin and
stdout, so nothing may print to stdout.

No seller token is needed to start: the tools that find a skill or add a
free one work without one. A server started without it says so in one line on stderr, for the
seller who meant to set it, and every seller tool says the same when called.

A person who starts it in a terminal gets one line on stderr saying what it
is waiting for: a stdio server waiting for its client's first message is
silent, and to someone who expected an install step that reads as a hang.
"""

from __future__ import annotations

import sys

from .client import SigrixClient, SigrixStoreClient
from .library import SigrixLibraryClient
from .server import configure, server

#: Shown only when stdin is a terminal. A client never sees it: it launches the
#: server with a pipe on stdin. The link is the README section a person needs
#: instead, and ends the line so a terminal's link detection stops at the anchor.
STARTUP_HINT = (
    "sigrix-mcp: this is an MCP server, waiting for an MCP client on stdin (Ctrl+C quits). "
    "Add it to your client's configuration instead: https://github.com/sigrix-io/sigrix-mcp#configure-your-client"
)

#: Shown, with the reason after it, whenever there is no usable token, to a terminal and a client alike: a client
#: that keeps its servers' stderr is where a seller who mistyped the variable
#: looks.
PUBLIC_ONLY_NOTICE = "sigrix-mcp: serving without a seller token, so the tools that publish do not work."


def main() -> None:
    seller = SigrixClient.from_env()
    configure(seller, SigrixStoreClient.from_env(), SigrixLibraryClient.from_env())
    if seller.token_problem:
        print(f"{PUBLIC_ONLY_NOTICE} {seller.token_problem}", file=sys.stderr, flush=True)
    # Before serving, which blocks. Then serve anyway: JSON-RPC typed in by hand
    # still gets answered.
    if sys.stdin.isatty():
        print(STARTUP_HINT, file=sys.stderr, flush=True)
    server.run("stdio")


if __name__ == "__main__":
    main()
