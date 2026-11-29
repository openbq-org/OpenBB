---
name: configure-mcp-server
description: This guide covers installation, configuration, authentication, tool discovery, prompt management, and client integration for `openbb-mcp-server`.
---

# Configure and Build the OpenBB MCP Server

This guide covers installation, configuration, authentication, tool discovery,
prompt management, and client integration for `openbb-mcp-server`.

---

## Installation

```
pip install openbb-mcp-server
```

This installs the `openbb-mcp` CLI command. To include the default OpenBB
extensions as tools, also install them:

```
pip install openbb
```

Or install individual extensions:

```
pip install openbb-equity openbb-economy
```

The `cli` extra adds `openbb-cli` and its four dispatcher tools
(`openbb_dispatch`, `openbb_batch_dispatch`, `openbb_list_commands`,
`openbb_describe_command`); `enable_cli_tools=false` turns them off:

```
pip install "openbb-mcp-server[cli]"
```

---

## Starting the Server

### Default (all installed OpenBB extensions)

```
openbb-mcp
```

Defaults: `--host 127.0.0.1 --port 8001 --transport streamable-http`

### With a Custom FastAPI Application

```
# File path with default instance name "app"
openbb-mcp --app ./my_app.py

# Explicit instance name
openbb-mcp --app ./my_app.py --name my_app

# Module import syntax
openbb-mcp --app my_package.app:my_app

# Factory function pattern
openbb-mcp --app ./my_app.py:create_app --factory
```

### Transport Options

| Transport | Flag | Use Case |
|---|---|---|
| `streamable-http` | `--transport streamable-http` | Default. HTTP-based, works with Cursor, VS Code |
| `sse` | `--transport sse` | Legacy Server-Sent Events. Required by Cline |
| `stdio` | `--transport stdio` | Standard I/O. Used by Claude Desktop |

---

## CLI Arguments

| Argument | Description | Default |
|---|---|---|
| `--app <path>` | Path to FastAPI application file or `module:instance` (mutually exclusive with `--spec`) | OpenBB default app |
| `--name <name>` | Name of the FastAPI instance or factory function | `app` |
| `--factory` | Treat `--name` as a factory function | `false` |
| `--spec <path>` | Path to an `openbb-cli` generated `.spec` file. Synthesizes a FastAPI proxy app whose routes forward to the spec's `base_url`; FastMCP exposes those routes as MCP tools. Mutually exclusive with `--app`. | None |
| `--config-file <path>` | Path to an `openbb.toml` config file. Highest-priority TOML layer in the cascade. Also honored via `OPENBB_MCP_CONFIG` / `OPENBB_API_CONFIG` / `OPENBB_CONFIG`. | None |
| `--host <host>` | Server host | `127.0.0.1` |
| `--port <port>` | Server port | `8001` |
| `--transport <type>` | `streamable-http`, `sse`, or `stdio` | `streamable-http` |
| `--default-categories <csv>` | Categories served when tool discovery is off | `all` |
| `--allowed-categories <csv>` | The only categories served, with or without discovery | All categories |
| `--tool-discovery` | Hide the tools behind `available_categories`, `available_tools`, `search_tools`, and `call_tool` | Discovery disabled |
| `--system-prompt <path>` | Path to a `.txt` system prompt file | None |
| `--server-prompts <path>` | Path to a `.json` server prompts file | None |

Every other `--key value` is routed by name: an `MCPSettings` field sets that
setting (`--enable-cli-tools false`, `--server-auth '["user", "pass"]'`),
`--httpx-<option>` sets an option of the httpx client that calls the API
(`--httpx-verify false`), and anything else is passed to uvicorn
(`--log-level debug`).

---

## Spec-Driven Proxy Mode

Instead of importing a FastAPI app in-process, the launcher can synthesize one
from an `openbb-cli` generated `.spec` file. Each command in the spec becomes
a FastAPI route that proxies to the spec's recorded `base_url`. FastMCP walks
those routes and exposes them as MCP tools — same tool surface as a normal
`--app` install, but the heavy `import openbb` lives on the upstream server.

### Generating a spec

The spec is produced by `openbb-cli`:

```bash
openbb --generate-spec --server https://api.example.com --output cli.spec
```

This fetches `/openapi.json` from the server and writes a precomputed `.spec`
file with every command's URL path, method, parameter schema, and a
`content_sha256` integrity hash.

### Single-spec launch

```bash
openbb-mcp --spec /etc/openbb/cli.spec
```

Or via TOML (`--config-file openbb.toml`):

```toml
[mcp.spec]
path = "/etc/openbb/cli.spec"
# Optional: override the spec's recorded base_url at deploy time.
base_url = "https://upstream.example.com"
# Optional: pinned SHA-256. When set, the launcher recomputes the spec's
# canonical-JSON hash and refuses to start unless it matches — protects
# against silent file drift when the spec is fetched at deploy time.
content_sha256 = "abc123..."

[mcp.spec.headers]
# Static headers injected on every proxied upstream request.
# ``$VAR`` / ``${VAR}`` are substituted from the current environment;
# entries with unresolved variables are skipped with a warning.
Authorization = "Bearer $OPENBB_UPSTREAM_TOKEN"
X-API-Key     = "$OPENBB_UPSTREAM_KEY"
```

`--spec` and `--app` are mutually exclusive.

### Multi-spec mounting

Each `[mcp.spec.NAME]` subtable mounts an independent spec under its own
prefix. FastMCP turns the union of all mounted routes into MCP tools; per-spec
hooks fire on every tool dispatch into that spec's mount.

```toml
[mcp.spec.equity]
path = "/etc/openbb/equity.spec"
mount = "/equity"                          # optional; defaults to "/<name>"
content_sha256 = "abc..."
[mcp.spec.equity.headers]
Authorization = "Bearer $EQUITY_TOKEN"
[mcp.spec.equity.auth]
hooks = ["my_pkg.auth:equity_token_check"]
[mcp.spec.equity.middleware]
hooks = ["my_pkg.middleware:equity_rate_limit"]

[mcp.spec.crypto]
path = "/etc/openbb/crypto.spec"
[mcp.spec.crypto.headers]
X-API-Key = "$CRYPTO_KEY"
```

---

## openbb.toml Cascade

The launcher reads the same layered TOML cascade openbb-core ships with,
lowest priority first:

```
pyproject.toml [tool.openbb] (so [tool.openbb.mcp]) → user-global ~/.openbb_platform/openbb.toml
  → project openbb.toml (walking up from CWD) → --config-file PATH (explicit)
```

Every layer is optional, and `.openbb.toml` works in place of `openbb.toml`.
`--config-file` (or `OPENBB_MCP_CONFIG` / `OPENBB_API_CONFIG` /
`OPENBB_CONFIG`) is the highest-priority TOML layer. `[mcp]` values are
applied like CLI flags: a CLI flag beats them, and they beat `OPENBB_MCP_*`
environment variables. `[env]` entries never replace a variable already set
in the shell or a `.env` file.

### Top-level tables

| Table | Purpose |
|---|---|
| `[mcp]` | Default values for any of the `--*` CLI flags (CLI wins). |
| `[mcp.spec]` | Single-spec proxy mode (path, base_url, content_sha256, headers). |
| `[mcp.spec.NAME]` | Multi-spec mount (path, base_url, content_sha256, headers, auth, middleware). |
| `[mcp.auth]` | Top-level auth hook list. |
| `[mcp.middleware]` | Top-level middleware hook list. |
| `[env]` | Env vars pushed into `os.environ` before any heavy import runs. Existing shell env vars are NEVER clobbered. Values support `$VAR` / `${VAR}` substitution. |

### Auth and middleware hooks

Both `[mcp.auth]` and `[mcp.middleware]` accept a `hooks` list of
`module:attr` entry points. Each hook is a 2-arg async function
`async def hook(request, call_next)` and is wrapped as a
`Middleware(BaseHTTPMiddleware, dispatch=fn)` on the MCP server's ASGI stack.

```toml
[mcp.auth]
hooks = ["my_pkg.auth:bearer_token_check"]

[mcp.middleware]
hooks = ["my_pkg.middleware:rate_limit", "my_pkg.middleware:request_logger"]
```

Auth hooks register before middleware hooks; within each list, registration
order matches TOML order. Per-spec hooks (under `[mcp.spec.NAME.auth]` /
`[mcp.spec.NAME.middleware]`) are scoped to that spec's mounted sub-app.
The top-level hooks wrap the HTTP transports (`streamable-http`, `sse`);
the `stdio` transport has no HTTP stack, so they do not run there.

### Env injection

```toml
[env]
OPENBB_MCP_HOST = "0.0.0.0"
# Values support shell-style $VAR / ${VAR} substitution.
OPENBB_GITHUB_TOKEN = "$GITHUB_TOKEN"
```

Useful in containers to inject `OPENBB_*` keys without shell exports. Any key
already present in the real environment is preserved.

---

## Configuration Precedence

Settings are resolved in this order (highest priority first):

1. **CLI arguments** — command-line flags
2. **`[mcp]` table of the `openbb.toml` cascade** — applied like CLI flags; `--config-file PATH` > project `openbb.toml` > user-global `~/.openbb_platform/openbb.toml` > `[tool.openbb.mcp]` in `pyproject.toml`
3. **Environment variables** — `OPENBB_MCP_` prefixed, including those set by `[env]`
4. **JSON settings file** — `~/.openbb_platform/mcp_settings.json`, written with the defaults on first run
5. **Defaults** — built-in MCPSettings defaults

### Config File Example

Create `~/.openbb_platform/mcp_settings.json`:

```json
{
    "name": "My MCP Server",
    "default_tool_categories": ["equity", "economy"],
    "enable_tool_discovery": false,
    "describe_responses": false,
    "system_prompt_file": "/path/to/system_prompt.txt",
    "server_prompts_file": "/path/to/prompts.json"
}
```

### Environment Variables

All settings map to `OPENBB_MCP_` prefixed environment variables:

```
OPENBB_MCP_NAME="My MCP Server"
OPENBB_MCP_DEFAULT_TOOL_CATEGORIES="equity,economy,crypto"
OPENBB_MCP_ENABLE_TOOL_DISCOVERY=true
OPENBB_MCP_SYSTEM_PROMPT_FILE="/path/to/prompt.txt"
OPENBB_MCP_SERVER_PROMPTS_FILE="/path/to/prompts.json"
```

---

## Settings Reference

### Server Identity

| Setting | Env Var | Type | Default |
|---|---|---|---|
| `name` | `OPENBB_MCP_NAME` | `str` | `"OpenBB MCP"` |
| `description` | `OPENBB_MCP_DESCRIPTION` | `str` | Auto-generated |
| `version` | `OPENBB_MCP_VERSION` | `str \| None` | `None` |
| `instructions` | `OPENBB_MCP_INSTRUCTIONS` | `str \| None` | `None` (the system prompt, when one is loaded) |
| `mask_error_details` | `OPENBB_MCP_MASK_ERROR_DETAILS` | `bool \| None` | `None` |

### Tool Configuration

| Setting | Env Var | Type | Default |
|---|---|---|---|
| `default_tool_categories` | `OPENBB_MCP_DEFAULT_TOOL_CATEGORIES` | `list[str]` | `["all"]` |
| `allowed_tool_categories` | `OPENBB_MCP_ALLOWED_TOOL_CATEGORIES` | `list[str] \| None` | `None` |
| `enable_tool_discovery` | `OPENBB_MCP_ENABLE_TOOL_DISCOVERY` | `bool` | `false` |
| `enable_cli_tools` | `OPENBB_MCP_ENABLE_CLI_TOOLS` | `bool` | `true` |
| `list_page_size` | `OPENBB_MCP_LIST_PAGE_SIZE` | `int \| None` | `None` |
| `describe_responses` | `OPENBB_MCP_DESCRIBE_RESPONSES` | `bool` | `false` |
| `api_prefix` | `OPENBB_MCP_API_PREFIX` | `str \| None` | `None` |

`enable_cli_tools` registers the `openbb-cli` dispatcher tools when
`openbb-cli` is installed. `mask_error_details` hides exception details from
clients.

### Prompt Configuration

| Setting | Env Var | Type | Default |
|---|---|---|---|
| `system_prompt_file` | `OPENBB_MCP_SYSTEM_PROMPT_FILE` | `str \| None` | `None` |
| `server_prompts_file` | `OPENBB_MCP_SERVER_PROMPTS_FILE` | `str \| None` | `None` |
| `default_skills_dir` | `OPENBB_MCP_DEFAULT_SKILLS_DIR` | `str \| None` | Built-in skills dir |
| `skills_reload` | `OPENBB_MCP_SKILLS_RELOAD` | `bool` | `false` |
| `skills_providers` | `OPENBB_MCP_SKILLS_PROVIDERS` | `list[str] \| None` | `None` |

### HTTP Transport

| Setting | Env Var | Type | Default |
|---|---|---|---|
| `uvicorn_config` | `OPENBB_MCP_UVICORN_CONFIG` | `dict` | `{"host": "127.0.0.1", "port": "8001"}` |
| `httpx_client_kwargs` | `OPENBB_MCP_HTTPX_CLIENT_KWARGS` | `dict` | `{}` |

`httpx_client_kwargs` configures the httpx client that sends tool calls to the
API (headers, timeout, TLS verification).

### Duplicate Handling

| Setting | Env Var | Type | Default |
|---|---|---|---|
| `on_duplicate` | `OPENBB_MCP_ON_DUPLICATE` | `str \| None` | `None` |

Options: `"warn"`, `"error"`, `"replace"`, `"ignore"`

### Module Exclusion

| Setting | Env Var | Type | Default |
|---|---|---|---|
| `module_exclusion_map` | `OPENBB_MCP_MODULE_EXCLUSION_MAP` | `dict \| None` | `None` |

Maps route path segments to Python modules: routes under a segment are hidden
while its module is imported. `None` uses `{"coverage": "openbb_core"}`, which
hides the platform's `coverage` routes; `{}` hides nothing. Data-processing
extensions (`technical`, `quantitative`, `econometrics`) are exposed when
installed. Pair them with `run_pipeline`, or leave them out with
`allowed_tool_categories` (or, with tool discovery off,
`default_tool_categories`).

---

## Authentication

Three authentication modes are available.

### Server-Side Authentication

Protect incoming MCP requests with a Bearer token:

```json
{
    "server_auth": ["username", "password"]
}
```

Or via environment variable:

```
OPENBB_MCP_SERVER_AUTH='["username", "password"]'
```

Clients must include `Authorization: Bearer <base64(username:password)>` in
their requests. The token is base64-encoded `username:password`.

### Client-Side Authentication

Authenticate outbound requests to downstream services:

```json
{
    "client_auth": ["api_user", "api_key"]
}
```

Or via environment variable:

```
OPENBB_MCP_CLIENT_AUTH='["api_user", "api_key"]'
```

This passes `auth=(user, pass)` to the httpx client used for internal requests.

### Programmatic Authentication

When using the server as a library, pass a custom `AuthProvider` to
`create_mcp_server()`:

```python
from openbb_mcp_server.app.app import create_mcp_server
from openbb_mcp_server.models.settings import MCPSettings

settings = MCPSettings()
mcp = create_mcp_server(settings, my_fastapi_app, auth=my_auth_provider)
```

---

## Tool Discovery

When `enable_tool_discovery` is `true`, the OpenBB tools are left out of the
tool list and these tools are available to the agent instead:

| Tool | Description |
|---|---|
| `available_categories` | Lists all tool categories with tool counts |
| `available_tools` | Lists the tools in a category with one-sentence descriptions |
| `search_tools` | Finds tools by a natural-language query and returns their full definitions |
| `call_tool` | Runs any tool by name with its arguments |

Discovery holds no per-session state: every client sees the same tool list, and
a hidden tool can also be called directly by name. It behaves the same over every
transport and protocol version, so the server is safe for multi-user deployments.

### Choosing the Served Categories

Use `allowed_tool_categories` to serve only some categories, with or without
discovery:

```
openbb-mcp --allowed-categories equity,economy,crypto
```

Routes in other categories are never registered: they can't be listed,
searched, or called, by name, through `call_tool`, or through `run_pipeline`.
`None` or `all` serves every category.

Without discovery, `default_tool_categories` also limits the served tools:

```
openbb-mcp --default-categories equity,economy
```

Tools outside these categories are registered but disabled, so they are not
listed and calling them fails with "Unknown tool". A route's
`mcp_config.enable` overrides this per tool. Nothing can re-enable a disabled
tool at runtime. With discovery on, `default_tool_categories` is ignored and
every allowed tool is reachable through `search_tools` and `call_tool`.

### Enabling Discovery

```
openbb-mcp --tool-discovery
```

Without discovery, all tools in `default_tool_categories` are listed and the
discovery tools are not registered.

---

## Tool Naming Convention

Tools are named from their API route path after stripping the API prefix:

| Route Path | Tool Name |
|---|---|
| `/equity/price/historical` | `equity_price_historical` |
| `/economy/cpi` | `economy_cpi` |
| `/my_app/process` | `my_app_process` |

The first path segment is the **category** and the second, on paths with three
or more segments, the **subcategory**; otherwise the subcategory is
`"general"`. `{placeholder}` segments are skipped, and a single-segment path
repeats its segment (`/hello` is `hello_hello`). When one path serves several
methods, the non-GET tools get a `_<method>` suffix (`demo_items` and
`demo_items_post`). A route's `mcp_config.name` replaces the generated name.

---

## Prompt System

The server supports three layers of prompts, all accessible via the
`list_prompts` and `get_prompt` tools. Bundled skills are served alongside them
as resources.

### 1. System Prompt (tag: `system`)

A plain text file loaded once at startup. Also exposed as
`resource://system_prompt`.

```
openbb-mcp --system-prompt /path/to/system_prompt.txt
```

### 2. Server Prompts JSON (tag: `server`)

A JSON file defining reusable prompts with optional arguments:

```json
[
    {
        "name": "analyze_stock",
        "description": "Framework for analyzing a stock.",
        "content": "Analyze {symbol} focusing on {aspect}.",
        "arguments": [
            {
                "name": "symbol",
                "type": "str",
                "description": "Ticker symbol"
            },
            {
                "name": "aspect",
                "type": "str",
                "default": "fundamentals",
                "description": "Analysis focus area"
            }
        ],
        "tags": ["analysis"]
    }
]
```

Argument types: `str`, `int`, `float`, `bool`, `list`, `dict`, `any`

Arguments with a `default` value are optional; those without are required.
Clients pass prompt arguments as strings (`{"aspect": "valuation"}`,
`{"years": "10"}`).

```
openbb-mcp --server-prompts /path/to/prompts.json
```

### 3. Inline Prompts (tag: route-specific)

Define prompts directly on FastAPI routes via `openapi_extra`:

```python
@router.command(
    methods=["GET"],
    openapi_extra={
        "mcp_config": {
            "prompts": [
                {
                    "name": "usage_guide",
                    "description": "How to use this endpoint.",
                    "content": "To analyze {symbol}, call this endpoint with...",
                }
            ]
        }
    },
)
async def my_endpoint(symbol: str) -> OBBject: ...
```

Each `{placeholder}` in `content` becomes an argument: a prompt argument of the
same name, else the endpoint parameter, else a required string. Arguments
without a default are required. The rendered prompt starts with
`Use the tool, <tool name>, to perform the following task.`, naming the
route's tool (including a name set with `mcp_config.name`), and the tool's
description lists its prompts.

### 4. Bundled Skills (Resources)

Skill guides are exposed as MCP resources discoverable via `list_resources()`.
Each skill is accessible at a `skill://<name>/SKILL.md` URI.

```
# Discover available skills
list_resources()  # returns skill://develop-extension/SKILL.md, etc.

# Read a specific skill
read_resource("skill://configure-mcp-server/SKILL.md")
```

Custom skills directory:

```
OPENBB_MCP_DEFAULT_SKILLS_DIR=/path/to/my/skills
```

Set to empty string to disable bundled skills:

```
OPENBB_MCP_DEFAULT_SKILLS_DIR=""
```

### Skills Reload

Enable hot-reload of skill files without restarting the server (useful during development):

```json
{
    "skills_reload": true
}
```

Or via environment variable:

```
OPENBB_MCP_SKILLS_RELOAD=true
```

### Vendor Skills Providers

Load skill directories from well-known vendor locations (e.g. `~/.claude/skills/`).
Sets the `skills_providers` list in `mcp_settings.json`:

```json
{
    "skills_providers": ["claude", "cursor"]
}
```

Or via environment variable (comma-separated):

```
OPENBB_MCP_SKILLS_PROVIDERS="claude,cursor"
```

Supported provider names:

| Name | Default Directory |
|---|---|
| `claude` | `~/.claude/skills/` |
| `cursor` | `~/.cursor/skills/` |
| `vscode` / `copilot` | `~/.copilot/skills/` |
| `codex` | `/etc/codex/skills/` + `~/.codex/skills/` |
| `gemini` | `~/.gemini/skills/` |
| `goose` | `~/.config/agents/skills/` |
| `opencode` | `~/.config/opencode/skills/` |

---

## Inline MCP Configuration (MCPConfigModel)

Control how individual routes appear in the MCP server via `openapi_extra`:

```python
@app.get(
    "/my_endpoint",
    openapi_extra={
        "mcp_config": {
            "expose": True,
            "mcp_type": "tool",
            "methods": ["GET"],
            "exclude_args": ["internal_param"],
            "prompts": []
        }
    },
)
```

The configuration is read from `openapi_extra["mcp_config"]`, or from
`openapi_extra["x-mcp"]` when `mcp_config` is absent. An invalid configuration
is logged and ignored for that route.

### MCPConfigModel Fields

| Field | Type | Default | Description |
|---|---|---|---|
| `expose` | `bool \| None` | `None` | Set `false` to hide route from MCP |
| `mcp_type` | `str \| None` | `None` | `"tool"`, `"resource"`, or `"resource_template"` |
| `methods` | `list[str] \| None` | `None` | The route's HTTP methods to serve; the others are left out (`"*"` for all) |
| `exclude_args` | `list[str] \| None` | `None` | Arguments left out of the tool schema; each needs a default, which then applies |
| `name` | `str \| None` | `None` | Tool name, replacing the one built from the path |
| `tags` | `list[str] \| None` | `None` | Tags added to the tool next to its category |
| `enable` | `bool \| None` | `None` | With discovery off, serve (`true`) or hide (`false`) the tool regardless of `default_tool_categories` |
| `describe_responses` | `bool \| None` | `None` | Keep (`true`) or cut (`false`) the response documentation in the tool description |
| `mime_type` | `str \| None` | `None` | MIME type of a route served as a resource |
| `prompts` | `list[dict]` | `[]` | Inline prompt definitions |

---

## What Agents Get

Beyond one tool per route, every server provides:

- **`run_pipeline`** — chains tools on the server, feeding an earlier step's
  `results` (or a chart artifact's rows) into a later step's argument, so
  data-processing tools (`technical_*`, `quantitative_*`, `econometrics_*`)
  receive price histories without them passing through the conversation. It
  calls only tools the server serves.
- **Parameter choices** — provider `choices` and widget `x-widget_config`
  options become an `enum`, or a "Valid values" note in the description, and
  an `optionsEndpoint` names the tool that lists the values. Options endpoints
  hidden from the API schema have no tool to name.
- **Chart artifacts** — a Plotly figure in a result (a figure route, or an
  OBBject `chart` from `chart: true`) is replaced by an OpenBB Workspace
  artifact: a `chart` artifact with rows and `chart_params` for line, bar,
  scatter, pie, and donut figures, else a `table` artifact of the figure's
  data.
- **Prompt and resource tools** — `list_prompts`, `get_prompt`,
  `list_resources`, and `read_resource` for clients without native prompt or
  resource support.
- **`openbb-cli` dispatcher tools** — with the `cli` extra and
  `enable_cli_tools`.
- **`install_skill`** — writes a skill into the bundled or a vendor skills
  directory. Skill names are limited to lowercase letters, digits, and single
  hyphens, `SKILL.md` must start with frontmatter whose `name` equals the
  skill name, and file paths must stay inside the skill
  directory, but any connected client can call it. When clients are
  untrusted, keep the skills directories read-only for the server process or
  require `server_auth`.

---

## Client Configuration Examples

### Claude Desktop (stdio transport)

In Claude Desktop's MCP config file:

```json
{
    "mcpServers": {
        "openbb-mcp": {
            "command": "uvx",
            "args": [
                "--from", "openbb-mcp-server",
                "--with", "openbb",
                "openbb-mcp",
                "--transport", "stdio"
            ]
        }
    }
}
```

For a custom app:

```json
{
    "mcpServers": {
        "openbb-mcp": {
            "command": "uvx",
            "args": [
                "--from", "openbb-mcp-server",
                "openbb-mcp",
                "--app", "./my_app.py",
                "--transport", "stdio"
            ]
        }
    }
}
```

### Cursor (streamable-http)

1. Start the server: `openbb-mcp`
2. In Cursor's `mcp.json`:

```json
{
    "mcpServers": {
        "openbb-mcp": {
            "url": "http://localhost:8001/mcp"
        }
    }
}
```

### VS Code (streamable-http)

1. Enable MCP in VS Code settings (Settings → Chat → MCP)
2. Start the server: `openbb-mcp`
3. Open Command Palette → "MCP: Add Server" → HTTP
4. Enter URL: `http://127.0.0.1:8001/mcp`

For the Cline VS Code extension, use `--transport sse`:

```
openbb-mcp --transport sse
```

### With Authentication

Start with server auth enabled:

```
openbb-mcp --host 0.0.0.0 --port 8001
```

With `mcp_settings.json`:

```json
{
    "server_auth": ["admin", "secretpass"]
}
```

Clients include the Bearer token in their configuration:

```json
{
    "mcpServers": {
        "openbb-mcp": {
            "url": "http://localhost:8001/mcp",
            "headers": {
                "Authorization": "Bearer YWRtaW46c2VjcmV0cGFzcw=="
            }
        }
    }
}
```

The token value is `base64("admin:secretpass")`.

---

## Advanced Configuration

### Lists and Dicts in Environment Variables

Lists can be passed as comma-separated strings:

```
OPENBB_MCP_DEFAULT_TOOL_CATEGORIES="equity,economy,crypto"
OPENBB_MCP_ALLOWED_TOOL_CATEGORIES="equity,economy"
```

Dicts and tuples must be JSON-encoded strings:

```
OPENBB_MCP_SERVER_AUTH='["user", "pass"]'
OPENBB_MCP_UVICORN_CONFIG='{"host": "0.0.0.0", "port": 8001, "log_level": "info"}'
OPENBB_MCP_HTTPX_CLIENT_KWARGS='{"timeout": 30, "verify": false}'
```

### SSL / HTTPS

Pass SSL config via Uvicorn:

```
openbb-mcp --ssl-keyfile /path/to/key.pem --ssl-certfile /path/to/cert.pem
```

Or in the config file:

```json
{
    "uvicorn_config": {
        "host": "0.0.0.0",
        "port": 443,
        "ssl_keyfile": "/path/to/key.pem",
        "ssl_certfile": "/path/to/cert.pem"
    }
}
```

### Using as a Library

```python
import asyncio
from fastapi import FastAPI
from openbb_mcp_server.app.app import create_mcp_server
from openbb_mcp_server.models.settings import MCPSettings

app = FastAPI()


@app.get("/hello")
async def hello():
    return "Hello World"


settings = MCPSettings(
    name="My Custom MCP",
    default_tool_categories=["all"],
    enable_tool_discovery=False,
)

mcp = create_mcp_server(settings, app)
mcp.run(transport="streamable-http")
```

---

## Workflow Summary

To configure and deploy an OpenBB MCP server:

1. **Install**: `pip install openbb-mcp-server` (plus any desired OpenBB extensions).
2. **Configure**: Create `~/.openbb_platform/mcp_settings.json` with desired settings.
3. **Add prompts**: Write a system prompt file and/or server prompts JSON.
4. **Start**: Run `openbb-mcp` with appropriate CLI flags.
5. **Connect**: Configure your MCP client (Claude Desktop, Cursor, VS Code) with the server URL or stdio command.
6. **Discover**: Use `available_categories`, `search_tools`, and `call_tool` to find and run tools.
7. **Iterate**: Adjust settings, add inline `mcp_config` to routes, add skill files.
