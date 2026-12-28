"""sigrix-mcp: find skills on Sigrix, add free ones to a library, and publish listings, from an MCP client.

A thin client, not a product. Every tool is one request to one route of
the Sigrix seller API or its public store API, except the one that adds a free
skill to the user's library, which signs in first. The server carries no model
calls and no validation of its own. It holds two secrets: the seller token,
which only the seller tools need, and the sign-in the user approved for adding
free skills. Nothing it does goes live: a
submission enters the platform's moderation queue, and a moderator decides.
"""

from __future__ import annotations

__version__ = "0.5.0"

#: The seller API version this release was written against. ``GET
#: /api/categories`` serves the platform's own ``api_version``; the client
#: refuses to run against any other value, because a route or a body the
#: platform reshaped would otherwise fail one tool at a time, confusingly.
SUPPORTED_API_VERSION = "1"

#: The same pin for the public store API, whose index (``GET /api/store/v1/``)
#: serves its own ``version``. The two are separate on purpose: a store API
#: that moved stops the tools that read the store and no seller tool, and the
#: reverse.
SUPPORTED_STORE_API_VERSION = "v1"

__all__ = ["SUPPORTED_API_VERSION", "SUPPORTED_STORE_API_VERSION", "__version__"]
