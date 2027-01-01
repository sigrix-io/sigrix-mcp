# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the versioning is
described in `VERSIONING.md`.

## [Unreleased]

### Changed

- The package needs `mcp` 2.4.1 and `httpx` 0.29.0 or newer.

## [0.5.0] — 2026-12-28

A MINOR release under `VERSIONING.md`: one new tool. No existing tool changes
its name, arguments, description or requests.

### Added

- **`add_free_skill`**, which adds a free skill to the user's Sigrix library.
  The user approves once, on the site, by typing a code the tool answers with;
  a later call adds the skill. While an approval is pending, a call checks for
  it once and waits at most ten seconds before it does; the request itself comes
  on top, under the package's usual timeout. It adds free skills only, cannot buy,
  and installs nothing: the site's own text on installing is relayed as it is.
  It needs no seller token and never sends one.

### Changed

- The server's instructions, the package's description and the line printed at a
  start without a seller token say that adding a free skill works too.
- When the HTTP library fails, a tool answers with this package's own sentence:
  a timeout, a failed connection, or an answer that is not valid HTTP. The
  library's line for each request is no longer printed to stderr.

### Security

- A malformed answer, or a status line, that quoted the request's
  `Authorization` header back put the seller token in front of the model or on
  stderr, through the HTTP library's error text and log. Neither is relayed or
  printed now.
- The server now keeps a second secret: the token of the sign-in the user
  approved, in a file with owner-only permissions in their own configuration
  folder.
  `SECURITY.md` says why it is a file, what that does not protect against, and
  how to end it.

## [0.4.0] — 2026-12-21

A MINOR release under `VERSIONING.md`: two new tools, and a server that starts
without a token. No existing tool changes its name, arguments or description. An
`item_id` that is not a plain id is now refused before anything is sent; every
id the platform issues is sent as before.

### Added

- **`search_skills` and `get_skill`**, which find a skill on Sigrix with no
  account: a search by keyword, category and price, with paging, and one
  skill's store entry. Every keyword has to match, and the description says so. Each is one GET to the public store API
  (`/api/store/v1/skills` and `/api/store/v1/skills/{slug}`) and carries no
  token. They answer the store's structured data as it is, with the store's own
  sentence on how a skill is got beside it. An entry is not the skill's text.
- `SUPPORTED_STORE_API_VERSION`, a pin for the store API like the seller API's.
  The store's index is read once a session, and a version this release does not
  know refuses the two store tools with an upgrade message. The two pins are
  independent: neither API's version stops the other's tools.

### Changed

- **The server starts without `SIGRIX_SELLER_TOKEN`**, where it exited with
  status 2. It says on stderr, at every such start, that the token is not set
  and how to set it. Every tool is still listed; one that needs the token
  answers with the same instructions and sends nothing. `list_categories`
  works without a token, as its description already said. A script that relied
  on the exit status to notice a missing token has to read stderr instead.
- An error answer that is not the platform's JSON, such as a proxy's HTML page,
  is relayed to the model up to 500 characters and says that it was cut. The
  platform's own refusals are still relayed in full.
- The package's description and the server's instructions say that it finds
  skills as well as publishes listings.

### Security

- `get_listing`, `update_draft`, `check_draft`, `submit_for_review` and
  `export_skill_md` put `item_id` into the request's path as it came, so an id
  holding `/`, `..` or `?` reached another route of the seller API with the
  token: `abc/submit?x=` made a check a submit. An `item_id` that is not one
  plain path segment is now refused, with nothing sent and no file written.
- A `SIGRIX_SELLER_TOKEN` with a line break or another control character inside
  it was repeated to the model in an HTTP error. It is now refused at start and
  by every seller tool, without being repeated.

### Fixed

- An error answer whose JSON is a list or a string, rather than an object,
  reaches the model as a refusal with its status. It was a bare
  `Error executing tool <name>`.

## [0.3.1] — 2026-12-13

A PATCH release under `VERSIONING.md`: one dependency marker and a README
section. No tool, argument or request body changes.

### Fixed

- **`uvx sigrix-mcp` installs on an Intel Mac** (#23). It stopped trying to
  build `cryptography` from source, which needs a Rust toolchain. The package
  comes in through `mcp` → `pyjwt[crypto]` → `cryptography`, and
  `cryptography` 49.0.0 and every release since publish macOS wheels for Apple
  Silicon only. A new dependency,
  `cryptography<49; sys_platform == 'darwin' and platform_machine == 'x86_64'`,
  holds Intel Macs, and an Intel Python under Rosetta, on 48.0.1, the last
  release with a `universal2` wheel. Apple Silicon, Linux and Windows resolve
  as before.

### Added

- A **Troubleshooting** section in the README: the error an Intel Mac printed
  on 0.3.0 and earlier, and the one-line uv setting that fixes an older copy.

## [0.3.0] — 2026-10-25

A MINOR release under `VERSIONING.md`: two new accepted values of every tool's
`item_type`, two new prompts, and changed descriptions. No tool is renamed or
removed, no argument changes, and nothing the server sends changes for the
three types it already covered. Listing the two new types needs the seller API
as Sigrix has served it since 2026-10-24: an older platform answers
`list_my_listings` for either with a 400, and leaves both out of an unfiltered
list.

### Added

- **MCP server and assistant listings**, the two types Sigrix has opened to
  every seller since this server covered prompts, personas and skills. Every
  tool that takes an `item_type` accepts `mcp_server` and `assistant`, and each
  goes through the same steps as the other three: `create_draft`,
  `update_draft`, `check_draft` until eligible, `submit_for_review`, with
  `list_my_listings` and `get_listing` to find and read one. Crews, agents and
  workforces stay off: they are built in Sigrix's own editors, which record
  the test run each needs before review.
- Prompts `draft_mcp_server_listing` and `draft_assistant_listing`, the brief
  each type is written to. An MCP server's covers its launch (`server`:
  `name`, `command`, `args`, `env`, `tools`, `auth_command`), the launches the
  platform refuses, and why a server launched by `npx` or `uvx` is listed
  free. An assistant's covers its prompt, its examples, the listings it can
  build on and the documents it can ask its buyer for.

### Fixed

- `scripts/sync_schemas.py` dropped every `description` and `summary` key on
  the way in, as prose written for the platform's maintainers, and with them the
  two *fields* of those names: a listing's `description`, on the models for
  registering, updating and listing categories, and an MCP server's `summary`. So
  `update_draft` never listed `description` among the keys it accepts, though
  every listing type takes one. The script now leaves a field's name alone and
  strips only the prose, and `tests/test_sync_schemas.py` holds both halves, the
  vendored document included.

### Changed

- `update_draft`'s description names each new type's fields. Its list of
  accepted keys comes from a refreshed `seller_api_openapi.json` and gains
  `summary (string)` and `server (object)`, which the platform's update body now
  declares where it took them before without naming them, and `free_feed_opt_out`
  and `knowledge`, which it had declared since the last refresh. It loses
  `workflow_demo_media_url` and `workflow_demo_caption`, which the platform no
  longer takes. An assistant's `more_examples` is named in the description and
  stays out of the list: the platform takes it undeclared, so that a malformed
  one is refused in its own words.
- `create_draft`'s description says that an MCP server's `description` becomes
  its one-line summary and that a paid one must be one Sigrix delivers. The
  server's instructions name all five types and all five prompts, built from
  the type list rather than written out a second time.
- The README says which types the server covers, and that it uploads no file
  but a SKILL.md: a paid MCP server's package and an assistant's document
  samples go up from the web form, and `check_draft` says when either is what
  is left.
- The README carries the project's logo above its title, and readers in
  GitHub's dark mode are shown a version drawn for it. The README is the PyPI
  page too, so the next release carries the logo there. Nothing in the package
  changes.

## [0.2.2] — 2026-10-03

A PATCH release under `VERSIONING.md`, and a README-only one: nothing in it
changes a tool name, an argument, a request body or a description, and the
server sends nothing new. It exists to carry *Configure your client* to PyPI,
where 0.2.1's page tells Cursor users to put their token in a workspace file.

### Fixed

- The README's *Configure your client* labelled the Claude Desktop and Cursor
  block with `.cursor/mcp.json`, the file Cursor reads from a workspace, and
  the seller token goes into that file with the block. A workspace file sits
  in a project, where it is easily committed. The label now names Cursor's
  user-level `~/.cursor/mcp.json`, and a line under the block says to keep the
  token out of the workspace file, as the VS Code entry already did for its
  own. `tests/test_readme.py` holds every file a client's label names to a
  user-level one. The token card on the Sigrix account page labels the block
  the same way. 0.2.1 reached PyPI with the old label; this release carries
  the new one there.
- The README's VS Code entry pointed at the Claude Desktop and Cursor block,
  unchanged, for `~/.copilot/mcp-config.json`. That file is GitHub Copilot
  CLI's as much as VS Code's, and Copilot's CLI reference requires `tools` on a
  local server and recommends `"type": "stdio"` for a configuration VS Code
  also reads. Copilot CLI 1.0.91 does load the unchanged block, filling in
  `"tools": ["*"]` itself (`copilot mcp list --json` shows it), but that is a
  default rather than the documented contract. The entry now has a block of
  its own with both keys, which is the block the Sigrix account card prints
  for VS Code, and the line for an older VS Code says to leave `tools` out of
  its `mcp.json`. `tests/test_readme.py` parses every block in the section and
  holds VS Code's to the Claude Desktop and Cursor block plus exactly those two
  keys.

## [0.2.1] — 2026-10-03

A PATCH release under `VERSIONING.md`: nothing in it changes a tool name, an
argument, a request body or a description. What an MCP client sees changes in
one place: a tool call that fails now carries the reason, where it carried
only `Error executing tool <name>`. A person who starts the server in a
terminal also gets a line on stderr saying what it is waiting for.

### Added

- `tests/test_workflow_pins.py` asserts that every `uses:` in both workflows
  names a 40-character commit and carries the `# vX.Y.Z` comment Dependabot
  rewrites. This repository now calls `sigrix-io/actions`, and those pins being
  ours makes them *more* important to hold, not less: `@main` would be
  convenient and would mean a change made in another repository reaching this
  one's release with no commit here to point at. `tests/test_release_workflow.py`
  narrows to the property only it covers — that the release stores no
  credential at all — rather than repeating the pin assertions.

### Changed

- The README opens with badges for the PyPI release, the Python versions, CI
  and the licence; *Get a token* links the settings card the token is made
  on; and a new *Where it fits* section places the server among the other
  projects Sigrix publishes. Its links to `CONTRIBUTING.md`, `VERSIONING.md`
  and `SECURITY.md` are absolute now: the README is the PyPI page too, and
  PyPI resolves a relative link against pypi.org, where none of those files
  are. The next release carries it there. Nothing the server sends changes.
- Dependabot opens one pull request per ecosystem instead of one per
  dependency. The branch ruleset only merges a pull request that is up to date
  with `main`, so each separate update merged put every other one behind.
  Nothing in the package changes.
- Both workflows now call `sigrix-io/actions`, a new repository holding the
  composite actions the Sigrix projects share. Eleven `uses:` lines across the
  three repositories named the same two upstream commit pins; here they drop
  to **zero** — every Python job is one `uses:` line, and the only upstream
  pins left in this repository are the two artifact actions, used once each.
  A pin only stays correct if something bumps it, and three Dependabot queues
  editing the same two actions is how mullion came to run floating tags while
  postern was pinned. The publish step is deliberately untouched: a reusable
  workflow cannot publish to PyPI, because trusted publishing matches the OIDC
  claim against the workflow that ran — which is why these are composite
  actions, that run inside the caller's job.

- Repository setup now matches the other open Sigrix repositories. CI gains a
  separate `lint` job, a `build` job that installs the built wheel into a clean
  environment, and a `ci-passed` aggregate job — one check to require on `main`,
  so adding a Python version to the matrix no longer means editing a branch
  protection rule to match. The build job is what would now catch
  `seller_api_openapi.json` failing to ship: `server.py` reads it through
  `importlib.resources`, and an editable install finds it in the source tree
  whether or not the wheel carries it.
- `ruff` and `mypy` are pinned exactly in the dev extra, and both CI jobs
  install them from there rather than naming a version of their own — so a
  local `ruff format` and the CI check cannot disagree, and an unrelated
  checker release cannot turn a commit that changed nothing red. The ruff
  rule set gains `SIM` (flake8-simplify); line length stays at 120.
- `SECURITY.md` now states what is and is not in scope, including the
  filesystem reach of `import_skill_md` and `export_skill_md` and where the
  MCP client's approval prompt is the boundary. `CONTRIBUTING.md` publishes
  the review queues, and both it and the README list the checks CI runs.
- `release.yml` gains the guards the sibling repositories run: a fork guard, a
  non-cancelling concurrency group, `twine check`, a changelog gate, and a
  wheel-installed run of the suite. The tag/version check now reads the built
  wheel rather than `pyproject.toml`, so it compares the tag against what was
  actually packaged.

### Added

- `release.yml` gains a `verify` job, adapted from `sigrix-io/postern`: after
  the upload, it installs `sigrix-mcp==<tag>` from PyPI **by name** and runs
  it. An upload that succeeds is not the same as a package anyone can
  install, and the two look identical from the publish step — a green tick.
  This is what tells them apart, and it is the only check here that exercises
  the artifact the world actually gets rather than a local file. Its retry
  window is ten minutes rather than postern's two and a half, because
  VERSIONING.md tells a reader to allow about that long for the index's CDN
  cache, and a check that gave up sooner than the documentation says to wait
  would report a healthy release as a failure.
- The package now ships type information: `src/sigrix_mcp/py.typed` and the
  `Typing :: Typed` classifier, with a `types` job running `mypy --strict` on
  every change. That is a promise to consumers — their checker will trust
  these annotations rather than infer around them — so CI now proves both
  halves of it: the annotations check, and the marker actually ships in the
  wheel. Fixing the two errors strict mode found also removed an `Any` that
  was escaping `_load_schema` into every caller.
- `CODE_OF_CONDUCT.md`, issue forms, a pull request template, and a Dependabot
  configuration for the pip and github-actions ecosystems — the same set the
  other open repositories carry. Dependabot is also what keeps the publish
  action's commit pin current, which nothing moved before.

### Fixed

- A tool that fails now tells the model why. From mcp 2.1 the SDK reports
  anything a tool raises other than `ToolError` as a bare `Error executing tool
  <name>`, keeping the reason on the server's stderr, and every failure this
  server anticipates was raised some other way — so the platform's own words
  never reached the model: not the publish gate's missing labels on a refused
  `submit_for_review`, not the version pin's "upgrade", not the SKILL.md
  parser's message. A seller's `import_skill_md` failed twice with nothing else
  to go on. A refusal from the platform, an argument a tool refuses itself, a
  file it cannot read or write and a platform it cannot reach are now raised as
  `ToolError`; anything else is still a crash, and its text still stays on the
  server. The tests read failures through a real client session now, because
  calling a tool function directly skips the layer that decides what the model
  sees — which is how the suite stayed green throughout. No tool name,
  argument, description or request body changes.
- Started by hand in a terminal, the server now says what it is doing: one
  line on **stderr**, naming it an MCP server waiting for an MCP client on
  stdin, pointing at the README's *Configure your client*, and saying Ctrl+C
  quits. Then it serves as before, so JSON-RPC typed in by hand is still
  answered. A seller on macOS pasted the README's install line into a terminal
  and saw nothing until Ctrl+C: the token check had passed, and the SDK was
  waiting, correctly and silently, for a first message that was never coming.
  The line appears only when stdin is a terminal, which it never is when a
  client launches the server (a client hands it a pipe), and never on stdout,
  the protocol channel. `tests/test_main.py` pins both, in-process and against
  the running server on a pseudo-terminal.
- The README's *Install* section put `uvx sigrix-mcp` in a code block, as if it
  were the install step, and that is the line the seller ran. It now says the
  MCP client runs that command itself, so there is nothing to install or run
  by hand, and that `pipx install sigrix-mcp` is only for a pinned, installed
  copy, whose `command` is then `sigrix-mcp`. *Configure your client* gains
  **VS Code**: the same `mcpServers` block in the user-level
  `~/.copilot/mcp-config.json`, the portable file VS Code's documentation now
  prefers for new servers, rather than a workspace file the token could be
  committed in.

### Security

- **Every** action in both workflows is now pinned to a commit with a
  `# vX.Y.Z` comment beside it, rather than to a mutable tag — the same SHAs
  `sigrix-io/postern` already carries. A tag is moved by whoever owns the
  action, so a retagged release could otherwise reach CI with nothing in this
  repository recording it. The Dependabot entry above is what keeps the pins
  from going stale, which is the other half of that trade.
- The release workflow pins `pypa/gh-action-pypi-publish` to a commit rather
  than to `release/v1`. That reference is a branch, so the step holding upload
  rights to PyPI could change under a tagged release with nothing here
  recording it. The pin is what the branch pointed at when it was made, so
  nothing about the current release changes; `tests/test_release_workflow.py`
  is what notices if it goes back, and that the workflow still stores no
  credential.

## [0.2.0] — 2026-09-20

A MINOR bump rather than a patch because a tool description changed, which is
what `VERSIONING.md` says that is — the release carries no new tool, no new
argument and no change to any request body.

### Fixed

- `update_draft` now states the **type** of every field it accepts, derived
  from the same vendored schema the field names already came from. The names
  were derived and the types discarded, so the description listed
  `compatibility` and `allowed_tools` side by side with nothing saying that the
  first is a string and the second a list of strings. Drafting a skill listing
  against the live platform, a model guessed and the platform refused the
  payload — a poor way to learn a type this package was already shipping.
  A union of two real types is left unlabelled rather than guessed at; every
  field on the current schema resolves to an honest one.

## [0.1.0] — 2026-09-18

First release, against seller API version `1`.

### Added

- Tools: `list_categories`, `list_my_listings`, `get_listing`, `create_draft`,
  `update_draft`, `check_draft`, `submit_for_review`, `import_skill_md`,
  `export_skill_md`.
- Prompts: `draft_prompt_listing`, `draft_persona_listing`, `draft_skill_listing`.
- The API version pin: the server refuses a platform whose `api_version` it
  does not know.
- Tool descriptions derived from the platform's OpenAPI document
  (`seller_api_openapi.json`, refreshed by `scripts/sync_schemas.py`).
