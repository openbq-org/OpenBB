"""OpenBB MCP Server."""

import asyncio
import json
import os
import re
import signal
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastmcp import FastMCP
from fastmcp.prompts import PromptArgument
from fastmcp.prompts.function_prompt import FunctionPrompt
from fastmcp.server.auth import AuthProvider
from fastmcp.server.providers.openapi import (
    OpenAPIResource,
    OpenAPIResourceTemplate,
    OpenAPITool,
)
from fastmcp.server.transforms import PromptsAsTools, ResourcesAsTools
from fastmcp.skills import Skill
from fastmcp.skills.provider import SkillsDirectoryProvider
from fastmcp.utilities.json_schema import compress_schema
from fastmcp.utilities.logging import get_logger
from fastmcp.utilities.openapi import HTTPRoute
from openbb_core.api.rest_api import app
from openbb_core.app.service.system_service import SystemService
from pydantic import Field
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from openbb_mcp_server.app.args import parse_args
from openbb_mcp_server.app.artifacts import (
    ChartArtifactMiddleware,
    artifact_output_schema,
)
from openbb_mcp_server.app.auth import get_auth_provider
from openbb_mcp_server.app.cli_tools import register_cli_tools
from openbb_mcp_server.app.discovery import OpenBBToolCatalog
from openbb_mcp_server.app.empty_results import EmptyResultMiddleware
from openbb_mcp_server.app.pipeline import register_pipeline_tool
from openbb_mcp_server.models.category_index import CategoryIndex
from openbb_mcp_server.models.mcp_config import (
    ArgumentDefinitionModel,
    is_valid_mcp_config,
)
from openbb_mcp_server.models.prompts import StaticPrompt
from openbb_mcp_server.models.settings import MCPSettings
from openbb_mcp_server.models.tools import CategoryInfo, SubcategoryInfo, ToolInfo
from openbb_mcp_server.service.mcp_service import MCPService
from openbb_mcp_server.utils.choices import expose_choices
from openbb_mcp_server.utils.fastapi import (
    get_api_prefix,
    process_fastapi_routes_for_mcp,
    route_naming,
    tool_name_for_route,
)

logger = get_logger(__name__)

_SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

_VENDOR_SKILLS_DIRS = {
    "claude": ("~/.claude/skills",),
    "cursor": ("~/.cursor/skills",),
    "vscode": ("~/.copilot/skills",),
    "copilot": ("~/.copilot/skills",),
    "codex": ("/etc/codex/skills", "~/.codex/skills"),
    "gemini": ("~/.gemini/skills",),
    "goose": ("~/.config/agents/skills",),
    "opencode": ("~/.config/opencode/skills",),
}


class _SkillsProvider(SkillsDirectoryProvider):
    """Skills directory provider that knows its install target."""

    def __init__(
        self, target: str, roots: Sequence[str | Path], *, reload: bool = False
    ) -> None:
        """Scan the roots and remember the install target name."""
        self.target = target
        super().__init__(roots, reload=reload)

    @property
    def root(self) -> Path:
        """Directory new skills are installed into."""
        return self._roots[0]

    def add(self, skill: Skill) -> bool:
        """Serve a skill from now on and return whether it replaced one."""
        replaced = skill.name in self._static
        self._static[skill.name] = skill
        return replaced


def _add_skills_provider(
    mcp: FastMCP, target: str, roots: Sequence[str | Path], reload: bool
) -> bool:
    """Register a skills provider, skipping it when a skill folder is invalid."""
    try:
        mcp.add_provider(_SkillsProvider(target, roots, reload=reload))
    except ValueError as exc:
        logger.error("Skipping '%s' skills: %s", target, exc)
        return False
    return True


def _extract_brief_description(full_description: str) -> str:
    """Extract only the brief description before the detailed API documentation."""
    if not full_description:
        return "No description available"
    brief, *_ = re.split(
        r"\n{2,}\*\*(?:Query Parameters|Responses):", full_description, maxsplit=1
    )
    return brief.strip() or "No description available"


def _get_mcp_config_from_route(fa_route: APIRoute | None) -> dict:
    """Extract the mcp_config dictionary from a FastAPI route's openapi_extra."""
    if fa_route is None:
        return {}
    extra = fa_route.openapi_extra or {}
    cfg = extra.get("mcp_config") or extra.get("x-mcp") or {}
    if isinstance(cfg, dict):
        return cfg
    return {}


def _without_arguments(schema: dict, names: list[str]) -> dict:
    """Return a tool input schema without the named arguments."""
    if not names:
        return schema
    return {
        **schema,
        "properties": {
            key: value
            for key, value in (schema.get("properties") or {}).items()
            if key not in names
        },
        "required": [key for key in schema.get("required", []) if key not in names],
    }


def _checked_skill_files(skill_dir: Path, files: dict[str, str]) -> None:
    """Raise ``ValueError`` unless every file of a skill stays inside its directory."""
    root = skill_dir.resolve()
    for filename in files:
        target = (skill_dir / filename).resolve()
        if Path(filename).is_absolute() or not target.is_relative_to(root):
            raise ValueError(
                f"Skill file '{filename}' must be a relative path inside the skill directory."
            )


def _read_system_prompt_file(file_path: str) -> str | None:
    """Read system prompt content from a text file."""
    try:
        prompt_path = Path(file_path)
        if prompt_path.exists() and prompt_path.is_file():
            return prompt_path.read_text(encoding="utf-8").strip()
    except Exception as e:
        logger.warning("Could not read system prompt file '%s': %s", file_path, e)
    return None


def _build_runtime_middleware() -> list:
    """Build middleware objects compatible with FastMCP.run(middleware=...)."""
    cors = SystemService().system_settings.api_settings.cors

    return [
        Middleware(
            CORSMiddleware,
            allow_origins=cors.allow_origins,
            allow_methods=cors.allow_methods,
            allow_headers=cors.allow_headers,
            allow_credentials=True,
            expose_headers=["Mcp-Session-Id"],
        )
    ]


def _trim_model_descriptions(schema: Any) -> Any:
    """Return ``schema`` with every object-model description cut to its first paragraph."""
    if isinstance(schema, list):
        return [_trim_model_descriptions(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    trimmed = {key: _trim_model_descriptions(value) for key, value in schema.items()}
    description = trimmed.get("description")
    if (
        trimmed.get("type") == "object"
        and "title" in trimmed
        and isinstance(description, str)
    ):
        trimmed["description"] = description.split("\n\n", 1)[0]
    return trimmed


def _returns_json(route: HTTPRoute) -> bool:
    """Return whether a route declares a JSON success response."""
    return any(
        "json" in media_type
        for status, response in route.responses.items()
        if status.startswith("2")
        for media_type in response.content_schema
    )


def _setup_file_system_prompt(mcp: FastMCP, settings: MCPSettings) -> None:
    """Set up system prompt from a file and expose it as a prompt and resource."""
    system_prompt_content = _read_system_prompt_file(settings.system_prompt_file or "")

    if not system_prompt_content:
        return

    def system_prompt_func() -> str:
        """Return the configured system prompt."""
        return system_prompt_content

    mcp.add_prompt(
        FunctionPrompt.from_function(
            system_prompt_func,
            name="system_prompt",
            description="This is the system prompt for the MCP Server."
            + " If you are an agent connected to this server,"
            + " please read this carefully to understand how to interact with, and utilize, the MCP features."
            + " This prompt provides essential guidance and usage instructions"
            + " for effective use of the tools and resources provided by this server.",
            tags={"system"},
        )
    )

    if not mcp.instructions:
        mcp.instructions = system_prompt_content

    @mcp.resource("resource://system_prompt")
    def system_prompt_resource() -> str:
        """Return the system prompt resource content."""
        return system_prompt_func()


def _add_prompts_from_json(mcp: FastMCP, settings: MCPSettings) -> None:
    """Load prompts from server_prompts_file and register them with mcp."""
    if not settings.server_prompts_file:
        return

    try:
        with open(settings.server_prompts_file, encoding="utf-8") as f:
            prompts_json: list = json.load(f) or []
    except Exception as e:
        logger.error("Failed to load prompts from JSON file: %s", e)
        return

    prompts_added: list = []
    for prompt_def in prompts_json:
        prompt_name = prompt_def.get("name", "")

        if not prompt_name:
            logger.error("Skipping prompt definition without a name: %s", prompt_def)
            continue

        prompt_description = prompt_def.get("description", "")

        if not prompt_description:
            logger.error(
                "Skipping prompt definition without a description: %s", prompt_def
            )
            continue

        prompt_content = prompt_def.get("content", "")

        if not prompt_content:
            logger.error("Skipping prompt definition without content: %s", prompt_def)
            continue

        if not isinstance(prompt_content, str):
            logger.error(
                "Skipping prompt definition with invalid content type. Expected string, got: %s",
                prompt_def,
            )
            continue

        arguments: list = []
        argument_defaults: dict = {}

        for arg in prompt_def.get("arguments") or []:
            try:
                validated_arg = ArgumentDefinitionModel(**arg).model_dump(
                    exclude_none=True
                )
                arguments.append(
                    PromptArgument(
                        name=validated_arg["name"],
                        description=validated_arg.get("description"),
                        required="default" not in validated_arg,
                    )
                )
                if "default" in validated_arg:
                    argument_defaults[validated_arg["name"]] = validated_arg["default"]
            except Exception as e:
                logger.error(
                    "Skipping argument definition in server prompt, %s, due to error: %s\nDefinition: %s",
                    prompt_name,
                    e,
                    arg,
                )

        prompt_tags = prompt_def.get("tags", [])
        tags = set(prompt_tags) if isinstance(prompt_tags, list | set) else set()
        tags.add("server")
        mcp.add_prompt(
            StaticPrompt(
                name=prompt_name,
                description=prompt_description,
                content=prompt_content,
                arguments=arguments if arguments else None,
                argument_defaults=argument_defaults,
                tags=tags,
            )
        )
        prompts_added.append(prompt_name)

    logger.info("Successfully added %d server prompts.", len(prompts_added))


def _add_inline_prompts(mcp: FastMCP, prompt_definitions: list) -> None:
    """Register inline prompts from route configurations with mcp."""
    inline_prompts_added: list = []
    for prompt_def in prompt_definitions:
        try:
            prompt_name = prompt_def["name"]
            prompt_description = prompt_def["description"]
            prompt_content = prompt_def["content"]
            prompt_arguments_def = prompt_def.get("arguments", [])
            prompt_tags = prompt_def.get("tags", [])
            tool = prompt_def.get("tool", "")

            tags = set(prompt_tags) if isinstance(prompt_tags, list | set) else set()
            tags.add("route-specific")
            tags.add(tool)

            arguments = []
            argument_defaults: dict = {}
            for arg in prompt_arguments_def:
                arguments.append(
                    PromptArgument(
                        name=arg["name"],
                        description=arg.get("description"),
                        required="default" not in arg,
                    )
                )
                if "default" in arg:
                    argument_defaults[arg["name"]] = arg["default"]

            mcp.add_prompt(
                StaticPrompt(
                    name=prompt_name,
                    description=prompt_description,
                    arguments=arguments,
                    argument_defaults=argument_defaults,
                    tags=tags,
                    content=prompt_content,
                )
            )
            inline_prompts_added.append(prompt_name)

        except (KeyError, TypeError) as e:
            logger.warning(
                "Skipping invalid prompt definition due to error: %s\nDefinition: %s",
                e,
                prompt_def,
            )
            continue

    if inline_prompts_added:
        logger.info("Successfully added %d inline prompts.", len(inline_prompts_added))


def _add_skills_default_prompt(mcp: FastMCP) -> None:
    """Register a default skills-awareness system prompt when no file prompt is configured."""
    _default_system_content = (
        "This server includes bundled skill guides that teach you how to "
        "use advanced OpenBB Platform capabilities. "
        "Use list_resources() to discover available skills at skill://<name>/SKILL.md URIs."
    )

    def _default_system_prompt() -> str:
        """Return default system prompt content."""
        return _default_system_content

    mcp.add_prompt(
        FunctionPrompt.from_function(
            _default_system_prompt,
            name="system_prompt",
            description=(
                "System prompt with guidance on discovering and using this server's bundled skills and tools."
            ),
            tags={"system"},
        )
    )

    if not mcp.instructions:
        mcp.instructions = _default_system_content

    logger.info("Added default system prompt with skill awareness nudge.")


def create_mcp_server(
    settings: MCPSettings,
    fastapi_app: FastAPI,
    httpx_kwargs: dict | None = None,
    auth: AuthProvider | tuple[str, str] | list[str] | None = None,
) -> FastMCP:
    """Create and configure the FastMCP server from a FastAPI app instance.

    Parameters
    ----------
    settings : MCPSettings
        The configuration options for the server.
    fastapi_app : FastAPI
        The FastAPI app whose routes become MCP components.
    httpx_kwargs : dict | None
        Keyword arguments for the httpx client that proxies tool calls.
    auth : AuthProvider | tuple[str, str] | list[str] | None
        A FastMCP auth provider, or ``(username, password)`` credentials for Bearer authentication.

    Returns
    -------
    FastMCP
        The configured FastMCP server instance.

    Raises
    ------
    TypeError
        If ``auth`` is neither an auth provider nor a pair of non-empty strings.
    """
    auth_provider = get_auth_provider(auth)

    category_index = CategoryIndex()
    _enabled_tools: set[str] = set()
    route_tools: list[tuple[HTTPRoute, OpenAPITool]] = []

    processed_data = process_fastapi_routes_for_mcp(fastapi_app, settings)

    route_lookup = processed_data.route_lookup
    api_prefix = get_api_prefix(settings)
    tool_prompts_map: dict = {}

    for prompt_def in processed_data.prompt_definitions:
        tool_name = prompt_def.get("tool")

        if tool_name:
            tool_prompts_map.setdefault(tool_name, []).append(
                {
                    "name": prompt_def.get("name"),
                    "description": prompt_def.get("description"),
                    "arguments": prompt_def.get("arguments", []),
                }
            )

    def customize_components(
        route: HTTPRoute,
        component: OpenAPITool | OpenAPIResource | OpenAPIResourceTemplate,
    ) -> None:
        """Apply naming, tags, enable/disable, and resource mime type using per-route config."""
        fa_route = route_lookup.get((route.path, route.method.upper()))
        mcp_cfg = _get_mcp_config_from_route(fa_route)

        if (exc := is_valid_mcp_config(mcp_cfg)) and isinstance(exc, Exception):
            logger.error(
                "Invalid MCP config found in route, '%s %s'."
                + " Skipping tool customization because of validation error ->\n%s",
                route.method,
                route.path,
                exc,
            )
            mcp_cfg = {}

        category, subcategory, _ = route_naming(route.path, api_prefix)
        component.name = tool_name_for_route(
            route.path,
            route.method.upper(),
            api_prefix,
            processed_data.exposed_methods,
            mcp_cfg.get("name"),
        )

        component.tags.add(category)
        extra_tags = mcp_cfg.get("tags") or []
        for t in extra_tags:
            component.tags.add(str(t))

        if isinstance(component, OpenAPITool):
            if component.parameters:
                component.parameters = _without_arguments(
                    _trim_model_descriptions(compress_schema(component.parameters)),
                    mcp_cfg.get("exclude_args") or [],
                )
            if component.output_schema is not None:
                component.output_schema = (
                    artifact_output_schema(
                        _trim_model_descriptions(
                            compress_schema(component.output_schema)
                        )
                    )
                    if _returns_json(route)
                    else None
                )
            route_tools.append((route, component))

        describe_override = mcp_cfg.get("describe_responses")
        if describe_override is False or (
            describe_override is None and not settings.describe_responses
        ):
            component.description = _extract_brief_description(
                component.description or ""
            )

        if isinstance(component, OpenAPITool):
            prompts = tool_prompts_map.get(component.name)
            if prompts:
                prompt_metadata_str = "\n\n**Associated Prompts:**"
                for p in prompts:
                    prompt_metadata_str += f"\n- **{p['name']}**: {p['description']}"
                    if p["arguments"]:
                        prompt_metadata_str += "\n  - Arguments: " + ", ".join(
                            [f"`{arg['name']}`" for arg in p["arguments"]]
                        )
                component.description = (
                    component.description or ""
                ) + prompt_metadata_str

        enable_override = mcp_cfg.get("enable")
        if isinstance(enable_override, bool):
            should_enable = enable_override
        elif "all" in settings.default_tool_categories or any(
            tag in settings.default_tool_categories
            for tag in getattr(component, "tags", set())
        ):
            should_enable = True
        else:
            should_enable = False

        if should_enable and isinstance(component, OpenAPITool):
            _enabled_tools.add(component.name)

        if isinstance(component, OpenAPIResource):
            mime_type = mcp_cfg.get("mime_type")
            if isinstance(mime_type, str) and mime_type:
                component.mime_type = mime_type

        if isinstance(component, OpenAPITool):
            category_index.register(
                category=category,
                subcategory=subcategory,
                tool_name=component.name,
                description=component.description or "",
            )

    httpx_client_kwargs = httpx_kwargs or settings.get_httpx_kwargs()

    fastmcp_kwargs = settings.get_fastmcp_kwargs()

    mcp = FastMCP.from_fastapi(
        app=fastapi_app,
        mcp_component_fn=customize_components,
        route_maps=processed_data.route_maps,
        httpx_client_kwargs=httpx_client_kwargs,
        auth=auth_provider,
        **fastmcp_kwargs,
    )

    tool_names = {
        route.path: tool.name
        for route, tool in route_tools
        if route.method.upper() == "GET"
    }
    for _, tool in route_tools:
        tool.parameters = expose_choices(tool.parameters, tool_names)
    mcp.add_middleware(ChartArtifactMiddleware())
    mcp.add_middleware(
        EmptyResultMiddleware(
            {tool.name for _, tool in route_tools if tool.output_schema is not None}
        )
    )

    all_registered = category_index.all_tool_names()
    if not settings.enable_tool_discovery and all_registered:
        mcp.disable(names=all_registered)
        if _enabled_tools:
            mcp.enable(names=_enabled_tools)

    if settings.system_prompt_file:
        _setup_file_system_prompt(mcp, settings)

    _add_prompts_from_json(mcp, settings)

    _add_inline_prompts(mcp, processed_data.prompt_definitions)

    _bundled_skills_loaded = False
    if settings.default_skills_dir:
        skills_dir = Path(settings.default_skills_dir)
        if skills_dir.is_dir():
            _bundled_skills_loaded = _add_skills_provider(
                mcp, "bundled", [skills_dir], settings.skills_reload
            )
            if _bundled_skills_loaded:
                logger.info("Loaded bundled skills from '%s'", skills_dir)

    if settings.skills_providers:
        for provider_name in settings.skills_providers:
            key = provider_name.lower().strip()
            vendor_dirs = _VENDOR_SKILLS_DIRS.get(key)
            if vendor_dirs:
                if _add_skills_provider(mcp, key, vendor_dirs, settings.skills_reload):
                    logger.info("Loaded vendor skills provider: '%s'", key)
            else:
                logger.warning(
                    "Unknown skills provider '%s'. Supported: %s",
                    key,
                    ", ".join(_VENDOR_SKILLS_DIRS),
                )

    _skills_loaded = _bundled_skills_loaded or bool(settings.skills_providers)
    if _skills_loaded and not settings.system_prompt_file:
        _add_skills_default_prompt(mcp)

    if settings.enable_tool_discovery:
        mcp.add_transform(OpenBBToolCatalog(category_index))

        @mcp.tool(tags={"admin"})
        def available_categories() -> list[CategoryInfo]:
            """List available tool categories and subcategories with tool counts."""
            categories = category_index.get_categories()
            return [
                CategoryInfo(
                    name=category_name,
                    subcategories=[
                        SubcategoryInfo(name=subcat_name, tool_count=len(tool_names))
                        for subcat_name, tool_names in sorted(subcategories.items())
                    ],
                    total_tools=sum(
                        len(tool_names) for tool_names in subcategories.values()
                    ),
                )
                for category_name, subcategories in sorted(categories.items())
            ]

        @mcp.tool(tags={"admin"})
        def available_tools(
            category: Annotated[
                str, Field(description="The category of tools to list")
            ],
            subcategory: Annotated[
                str | None,
                Field(
                    description="Optional subcategory to filter by. "
                    "Use 'general' for tools directly under the category."
                ),
            ] = None,
        ) -> list[ToolInfo]:
            """List the tools in a category; get their parameters with search_tools and run them with call_tool."""
            cat_data = category_index.get_subcategories(category)

            if cat_data is None:
                available = list(category_index.get_categories().keys())
                raise ValueError(
                    f"Category '{category}' not found. "
                    f"Available categories: {', '.join(sorted(available))}"
                )

            if subcategory:
                names = category_index.get_subcategory_names(category, subcategory)
                if not names:
                    raise ValueError(
                        f"Subcategory '{subcategory}' not found in category '{category}'. "
                        f"Available subcategories: {', '.join(sorted(cat_data.keys()))}"
                    )
            else:
                names = category_index.get_category_names(category)

            return [
                ToolInfo(name=name, description=category_index.get_description(name))
                for name in sorted(names)
            ]

    mcp.add_transform(PromptsAsTools(mcp))
    mcp.add_transform(ResourcesAsTools(mcp))

    register_pipeline_tool(mcp)

    if settings.enable_cli_tools:
        register_cli_tools(mcp)

    @mcp.tool(tags={"resource", "admin"})
    async def install_skill(
        skill_name: Annotated[
            str,
            Field(
                description=(
                    "Name of the skill (used as the directory name): 1-64 lowercase "
                    "letters, digits, and single hyphens. Must equal the 'name' in "
                    "the SKILL.md frontmatter."
                ),
            ),
        ],
        files: Annotated[
            dict[str, str],
            Field(
                description=(
                    "Dictionary of filename -> content for the skill directory. "
                    "Filenames are relative paths inside the skill directory. "
                    "Must include 'SKILL.md' as the main file, starting with "
                    "frontmatter holding 'name' and 'description'. "
                    "May include supporting files such as templates, examples, "
                    "or configuration snippets (e.g. 'pyproject.toml.template', 'example.py')."
                ),
            ),
        ],
        target: Annotated[
            str,
            Field(
                description=(
                    "Target skills provider to install into. "
                    "Use 'bundled' for the server's built-in skills directory, "
                    "or a vendor name: "
                    + ", ".join(f"'{k}'" for k in _VENDOR_SKILLS_DIRS)
                    + "."
                ),
            ),
        ] = "bundled",
    ) -> dict:
        """Install a skill (SKILL.md plus supporting files) and make it readable via list_resources and read_resource."""
        if "SKILL.md" not in files:
            raise ValueError(
                "The 'files' dict must include a 'SKILL.md' entry as the main skill file."
            )
        if not _SKILL_NAME.fullmatch(skill_name):
            raise ValueError(
                f"Invalid skill name '{skill_name}'. Use lowercase letters, digits,"
                " and single hyphens, with no leading or trailing hyphen."
            )

        target_key = target.lower().strip()
        providers = [p for p in mcp.providers if isinstance(p, _SkillsProvider)]
        target_provider = next((p for p in providers if p.target == target_key), None)

        if target_provider is None:
            raise ValueError(
                f"Target provider '{target}' not found or not loaded. "
                f"Available targets: {', '.join(p.target for p in providers)}"
            )

        root_dir = target_provider.root
        skill_dir = root_dir / skill_name
        _checked_skill_files(skill_dir, files)

        try:
            skill = Skill.from_files(files)
        except ValueError as exc:
            raise ValueError(f"Invalid skill '{skill_name}': {exc}") from exc
        if skill.name != skill_name:
            raise ValueError(
                f"The 'name' in SKILL.md ('{skill.name}') must match skill_name '{skill_name}'."
            )

        skill_dir.mkdir(parents=True, exist_ok=True)
        written_files: list[str] = []
        for filename, content in files.items():
            file_path = skill_dir / filename
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content, encoding="utf-8", newline="")
            written_files.append(filename)

        action = (
            "Updated"
            if target_provider.add(Skill.from_directory(skill_dir))
            else "Installed"
        )

        logger.info(
            "%s skill '%s' (%d files) in %s provider (root: %s)",
            action,
            skill_name,
            len(written_files),
            target,
            root_dir,
        )

        return {
            "status": action.lower(),
            "skill_name": skill_name,
            "target": target,
            "path": str(skill_dir),
            "files_written": written_files,
            "uri": f"skill://{skill_name}/SKILL.md",
        }

    return mcp


class SSEShutdownWrapper:
    """ASGI middleware to handle SSE connection shutdown gracefully."""

    def __init__(self, asgi_app: ASGIApp):
        """Initialize the SSEShutdownWrapper."""
        self.asgi_app = asgi_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Handle incoming ASGI requests."""
        if scope["type"] != "http":
            await self.asgi_app(scope, receive, send)
            return

        path = scope.get("path", "")

        if not path.endswith("/sse/"):
            await self.asgi_app(scope, receive, send)
            return

        response_started = False

        async def safe_send(message):
            """Wrap the send function to handle shutdown gracefully."""
            nonlocal response_started

            try:
                if message["type"] == "http.response.start":
                    response_started = True
                    await send(message)
                elif message["type"] == "http.response.body":
                    await send(message)
            except (ConnectionResetError, ConnectionAbortedError):
                pass
            except RuntimeError as e:
                if "Expected ASGI message" not in str(e):
                    raise
                if response_started:
                    return
                await send(
                    {
                        "type": "http.response.start",
                        "status": 200,
                        "headers": [(b"content-type", b"text/plain")],
                    }
                )
                await send(
                    {
                        "type": "http.response.body",
                        "body": b"Connection closed",
                        "more_body": False,
                    }
                )

        await self.asgi_app(scope, receive, safe_send)


async def stdio_main(mcp_server):
    """Run the MCP server in STDIO mode with signal handling."""
    loop = asyncio.get_running_loop()

    def signal_handler():
        """Signal handler to exit the process immediately."""
        logger.info("Shutdown signal received. Terminating process.")
        os._exit(0)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, signal_handler)
        except NotImplementedError:
            break

    logger.info("Starting OpenBB MCP Server in STDIO mode. Press Ctrl+C to stop.")

    await loop.run_in_executor(None, mcp_server.run, "stdio")


def launch_mcp() -> None:
    """Launch the OpenBB MCP server from the parsed CLI arguments and the layered settings."""
    parsed = parse_args()
    target_app = parsed["app"] if parsed["app"] is not None else app
    transport = parsed["transport"]

    mcp_service = MCPService()
    cli_overrides: dict = dict(parsed["uvicorn_overrides"])
    cli_overrides.update(parsed["mcp_overrides"])

    settings = mcp_service.load_with_overrides(**cli_overrides)

    try:
        http_run_kwargs = settings.get_http_run_kwargs()
        httpx_kwargs = settings.get_httpx_kwargs()

        mcp_server = create_mcp_server(
            settings, target_app, httpx_kwargs, auth=settings.server_auth
        )

        if transport == "stdio":
            asyncio.run(stdio_main(mcp_server))
        else:
            cors_middleware = _build_runtime_middleware()

            from openbb_mcp_server.app.config import get_bootstrapped_config
            from openbb_mcp_server.app.middleware import build_hook_middleware

            mcp_table = get_bootstrapped_config().get("mcp") or {}
            hook_middleware = build_hook_middleware(
                auth_hooks=(mcp_table.get("auth") or {}).get("hooks"),
                middleware_hooks=(mcp_table.get("middleware") or {}).get("hooks"),
            )

            run_kwargs: dict = {
                "transport": transport,
            }

            if http_run_kwargs.get("uvicorn_config"):
                uvicorn_config = http_run_kwargs["uvicorn_config"].copy()

                if "host" in uvicorn_config:
                    run_kwargs["host"] = uvicorn_config.pop("host")

                if "port" in uvicorn_config:
                    port = uvicorn_config.pop("port")
                    run_kwargs["port"] = int(port) if isinstance(port, str) else port

                if uvicorn_config:
                    run_kwargs["uvicorn_config"] = uvicorn_config

            run_kwargs["middleware"] = (
                cors_middleware + hook_middleware + [Middleware(SSEShutdownWrapper)]
            )

            mcp_server.run(**run_kwargs)

    except KeyboardInterrupt:
        logger.info("Shutdown requested via keyboard interrupt.")
        sys.exit(0)
    except Exception as e:
        logger.error("Server error: %s", e)
        sys.exit(1)


def main() -> None:
    """Back-compat shim — delegates to ``openbb_mcp_server.main:main``."""
    from openbb_mcp_server.main import main as _main

    _main()


if __name__ == "__main__":  # pragma: no cover
    main()
