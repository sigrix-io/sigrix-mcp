<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/sigrix-io/sigrix-mcp/main/.github/assets/logo-on-dark.svg">
    <img src="https://raw.githubusercontent.com/sigrix-io/sigrix-mcp/main/.github/assets/logo.svg" alt="sigrix-mcp" width="120">
  </picture>
</p>

# sigrix-mcp

[![PyPI](https://img.shields.io/pypi/v/sigrix-mcp)](https://pypi.org/project/sigrix-mcp/)
[![Python](https://img.shields.io/pypi/pyversions/sigrix-mcp)](https://pypi.org/project/sigrix-mcp/)
[![CI](https://github.com/sigrix-io/sigrix-mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sigrix-io/sigrix-mcp/actions/workflows/ci.yml)
[![Licence](https://img.shields.io/github/license/sigrix-io/sigrix-mcp)](https://github.com/sigrix-io/sigrix-mcp/blob/main/LICENSE)

Find skills on [Sigrix](https://sigrix.io), add free ones to your library, and publish prompt, persona, skill, MCP server and assistant listings, from the AI client you already write in — Claude Code, Claude Desktop, Cursor, VS Code, or any MCP client.

Finding a skill needs no account and no token. Adding a free one needs your approval, once, on the site. Publishing needs a seller API token.

A thin server over Sigrix's public store API and its seller API. It carries no model calls, no validation of its own, and no secret beyond your seller token and the sign-in you approve for adding free skills. Every submission goes through Sigrix's moderation queue; nothing goes live from here.

## Install

Nothing to install or run by hand: your MCP client runs `uvx sigrix-mcp` itself, from the configuration below, whenever it starts the server. You need [uv](https://docs.astral.sh/uv/), which provides `uvx`, and Python 3.11 or newer.

Run by hand in a terminal, it prints one line to stderr saying it is an MCP server waiting for a client, then waits on stdin for a client's JSON-RPC, as every stdio MCP server does. With no token set, a line before that one says so. Ctrl+C quits.

`pipx install sigrix-mcp` is only for keeping a pinned, installed copy. The `command` in your client's configuration is then `sigrix-mcp`, with no `args`, and the Claude Code line ends `-- sigrix-mcp`.

## Get a token

Only publishing needs one; to find skills or add a free one, skip to the next section.

Sign in to Sigrix, open [**Account → Settings**](https://sigrix.io/account/settings#seller-api-token), and create a **Seller API token**. It is shown once. The token can create, edit and submit *your own* drafts for review, and nothing else on your account: it cannot approve or publish, and it opens no other page or API. Revoke or regenerate it from the same card at any time; the old token stops working on the next request.

Give it to the server as `SIGRIX_SELLER_TOKEN`.

## Configure your client

**With no token**, to find skills and add free ones, the Claude Code line is:

```sh
claude mcp add sigrix -- uvx sigrix-mcp
```

and for Claude Desktop and Cursor, in the files named below:

```json
{
  "mcpServers": {
    "sigrix": {
      "command": "uvx",
      "args": ["sigrix-mcp"]
    }
  }
}
```

For VS Code, leave the `env` line out of its block below. The server says on stderr that it has no token, and a tool that needs one answers how to set it.

**With a token**, to publish as well:

**Claude Code**

```sh
claude mcp add sigrix -e SIGRIX_SELLER_TOKEN=sgx_... -- uvx sigrix-mcp
```

**Claude Desktop** (`claude_desktop_config.json`) and **Cursor** (`~/.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "sigrix": {
      "command": "uvx",
      "args": ["sigrix-mcp"],
      "env": { "SIGRIX_SELLER_TOKEN": "sgx_..." }
    }
  }
}
```

That is Cursor's user-level file. Keep the block out of a workspace `.cursor/mcp.json`: the token is in it, and a workspace file is easily committed.

**VS Code** (`~/.copilot/mcp-config.json`)

```json
{
  "mcpServers": {
    "sigrix": {
      "type": "stdio",
      "command": "uvx",
      "args": ["sigrix-mcp"],
      "env": { "SIGRIX_SELLER_TOKEN": "sgx_..." },
      "tools": ["*"]
    }
  }
}
```

That user-level file is the portable location VS Code prefers for new servers, and GitHub Copilot CLI's own; with `COPILOT_HOME` set, it is `$COPILOT_HOME/mcp-config.json`. The block is the one above with two keys added for Copilot: its reference requires `tools` on a local server, and `"type": "stdio"` is the type it recommends for a configuration VS Code also reads. Keep the block out of a workspace `.mcp.json` or `.vscode/mcp.json`: the token is in it, and a workspace file is easily committed. An older VS Code that does not read the file has its own user `mcp.json` (**MCP: Open User Configuration**, now deprecated): put the entry there under `servers` rather than `mcpServers`, and leave out `tools`.

`SIGRIX_BASE_URL` is optional and defaults to `https://sigrix.io`. For adding a free skill it must be the site's own public address: a site reached at any other is refused a sign-in.

## What it does

Tools:

| Tool | What it is |
| --- | --- |
| `search_skills` | The store's skills, by keyword, category and price, a page at a time. Every keyword must match, so one or two find more than a sentence. No token. |
| `get_skill` | One skill's store entry. No token. |
| `add_free_skill` | A free skill into your Sigrix library, once you have approved it. No seller token. |
| `list_categories` | The category slugs Sigrix accepts, with a sentence each. No token. |
| `list_my_listings` | Your listings, any status, newest first. |
| `get_listing` | One listing, as the web editor loads it. |
| `create_draft` | A new private draft. |
| `update_draft` | Fill or change its fields. |
| `check_draft` | What submit would refuse, in the platform's own words. |
| `submit_for_review` | Into the moderation queue. |
| `import_skill_md` | A SKILL.md on disk becomes a draft skill. |
| `export_skill_md` | A draft skill back as SKILL.md. |

A skill's entry is what the store lists about it (summary, category, price, seller, the tools it asks for), not its text. Its `url` is the skill's page, and each answer carries the store's own sentence on how a skill is got. Names, summaries and the rest of a listing's text are its seller's words.

### Adding a free skill

The first time, `add_free_skill` answers with an address and a code. You open the address yourself, sign in to Sigrix, type the code and read what the agent may do before you approve. Ask your agent to add the skill again and it is in your library, and the next ones need no new approval.

The agent can then add free skills to your library, and nothing else: it cannot buy. An added skill is in your library, not installed; the answer carries the site's own text on installing it, and this server runs none of it.

The sign-in is kept in a file, `sign-in-https-sigrix.io.json`, in `~/.config/sigrix-mcp` (or `$XDG_CONFIG_HOME/sigrix-mcp`) on Linux and macOS and in `%LOCALAPPDATA%\sigrix-mcp` on Windows. Every MCP client you run this server from shares it, so you approve once per machine, and the site shows the name of the client you approved from. It lasts 90 days. To end it sooner, sign the agent out on your account's [Plugins page](https://sigrix.io/account/plugins): the sign-in stops working at its next use, and the server then deletes the file. Deleting the file alone does not sign the agent out.

Two things can surprise you. If two clients finish a sign-in at the same moment, the Plugins page can list two agents, and only the one saved last is used; sign the other out there. And a call you cancel may still add the skill.

Prompts: `draft_prompt_listing`, `draft_persona_listing`, `draft_skill_listing`, `draft_mcp_server_listing`, `draft_assistant_listing` — the brief a good listing of each type is written to. Give one an idea and it drafts, checks and asks you before submitting.

Every tool that takes an `item_type` takes one of `prompt`, `persona`, `skill`, `mcp_server` and `assistant`: the types Sigrix lets every seller list. Crews, agents and workforces are built in Sigrix's own editors, which record the test run each needs before review.

The server pins the version of each API it was written against, and the tools on an API refuse to run against a platform that serves another version of it; upgrade when they tell you to. The two are checked apart, so a change to one leaves the other's tools working.

## What it does not do

It does not publish anything. A submitted listing is `pending_review` until a moderator approves it, and you can keep editing it in the web wizard at the `edit_url` every tool returns. It does not read your purchases, and of anyone else's listings it reads only what the public store shows of a skill. It buys nothing: `add_free_skill` adds free skills only, and installs none. It never sends your seller token anywhere but the `Authorization` header of seller API requests to the base URL you configured; requests to the store carry no token, and adding a skill uses the sign-in you approved, never the seller token.

It uploads no file but a SKILL.md. A paid MCP server is one Sigrix delivers, so its package goes up from the listing's web form (or your CI), and each document an assistant asks its buyer for needs a sample, uploaded in its web wizard; `check_draft` says when either is what is left.

## Troubleshooting

**`uvx sigrix-mcp` fails to build `cryptography` on an Intel Mac.** The error reads `Failed to build cryptography`, followed by a Rust or maturin traceback, and an MCP client reports that the server exited before the initialize handshake. `cryptography` 49 and later publish macOS wheels for Apple Silicon only, so on an Intel Mac, or an Intel Python under Rosetta, uv tries to compile it. From 0.3.1 this package keeps Intel Macs on the last release with a wheel, and the newest `uvx sigrix-mcp` installs with no setting. A copy uv cached from 0.3.0 or earlier still fails, so either run `uvx sigrix-mcp@latest` once or add this line to `~/.config/uv/uv.toml`:

```toml
no-build-package = ["cryptography"]
```

uv then never compiles `cryptography` and picks a release with a wheel for your Mac.

## Where it fits

sigrix-mcp is one of the open-source projects [Sigrix](https://sigrix.io) publishes. It is an agent's way to find a skill and add a free one, and a seller's way in: a draft goes from your editor through the seller API into the review queue. Every project Sigrix publishes, and a map of how they connect: [sigrix.io/open-source](https://sigrix.io/open-source).

## Development

```sh
pip install -e ".[dev]"
ruff check .
ruff format --check .
mypy --strict src/sigrix_mcp
pytest
```

`scripts/sync_schemas.py <base-url>` refreshes the API schema the tool descriptions are derived from.

The package ships type information (`py.typed`), so your own checker uses these annotations rather than inferring around them.

[CONTRIBUTING.md](https://github.com/sigrix-io/sigrix-mcp/blob/main/CONTRIBUTING.md) has the scope and the review queues, [VERSIONING.md](https://github.com/sigrix-io/sigrix-mcp/blob/main/VERSIONING.md) says what a version bump means, and [SECURITY.md](https://github.com/sigrix-io/sigrix-mcp/blob/main/SECURITY.md) is where a vulnerability goes — not the tracker.

## Licence

Apache-2.0. The Sigrix name and logo are not covered by the licence — see `NOTICE`.
