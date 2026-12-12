"""Tests for skill providers, the skills system prompt, and ``install_skill``."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastmcp import Client
from fastmcp.exceptions import ToolError
from fastmcp.skills import Skill

from openbb_mcp_server.app.app import (
    _VENDOR_SKILLS_DIRS,
    _SkillsProvider,
    create_mcp_server,
)
from openbb_mcp_server.models.settings import MCPSettings

SKILLS_DIR = Path(MCPSettings().default_skills_dir or "")
EXPECTED_SKILLS = {
    "develop-extension": "Build an OpenBB Platform Extension",
    "build-workspace-app": "Build and Run OpenBB Workspace Applications",
    "configure-mcp-server": "Configure and Build the OpenBB MCP Server",
    "work-with-server": "Working With the OpenBB MCP Server",
    "use-openbb-cli": "Using the openbb-cli",
}


def _skill_md(name: str, body: str = "# Skill\n") -> str:
    return f"---\nname: {name}\ndescription: A test skill.\n---\n{body}"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


def _server(**settings):
    return create_mcp_server(MCPSettings(**settings), FastAPI())


def _skills_providers(server) -> list[_SkillsProvider]:
    return [p for p in server.providers if isinstance(p, _SkillsProvider)]


async def _install(server, **arguments) -> dict:
    async with Client(server) as client:
        result = await client.call_tool("install_skill", arguments)
    return result.structured_content or {}


async def _system_prompt_text(server) -> str | None:
    async with Client(server) as client:
        names = {prompt.name for prompt in await client.list_prompts()}
        if "system_prompt" not in names:
            return None
        result = await client.get_prompt("system_prompt")
    return result.messages[0].content.text


class TestSkillsProviders:
    """Bundled and vendor skill providers."""

    def test_bundled_provider_uses_package_skills_by_default(self):
        """Default settings load the skills shipped inside the installed package."""
        providers = _skills_providers(_server())
        assert [(p.target, p.root) for p in providers] == [
            ("bundled", SKILLS_DIR.absolute())
        ]

    def test_custom_skills_dir_provider(self, tmp_path):
        """A custom ``default_skills_dir`` becomes the bundled provider's root."""
        skills_dir = tmp_path / "skills"
        skills_dir.mkdir()
        providers = _skills_providers(_server(default_skills_dir=str(skills_dir)))
        assert [p.root for p in providers] == [skills_dir]
        assert providers[0]._reload is False

    def test_skills_reload_passed_to_provider(self, tmp_path):
        """``skills_reload=True`` is forwarded to the bundled provider."""
        skills_dir = tmp_path / "skills"
        skills_dir.mkdir()
        server = _server(default_skills_dir=str(skills_dir), skills_reload=True)
        assert _skills_providers(server)[0]._reload is True

    @pytest.mark.parametrize("skills_dir", [None, "", "missing"])
    def test_no_provider_without_skills_dir(self, tmp_path, skills_dir):
        """An unset, empty, or missing skills directory adds no provider."""
        value = str(tmp_path / skills_dir) if skills_dir == "missing" else skills_dir
        assert _skills_providers(_server(default_skills_dir=value)) == []

    def test_invalid_bundled_skill_is_skipped(self, tmp_path, app_caplog):
        """A bundled directory holding an invalid skill adds no provider."""
        bad = tmp_path / "bad_name"
        bad.mkdir()
        (bad / "SKILL.md").write_text(_skill_md("bad_name"), encoding="utf-8")
        server = _server(default_skills_dir=str(tmp_path))
        assert _skills_providers(server) == []
        assert "Skipping 'bundled' skills" in app_caplog.text

    def test_vendor_skills_provider_map_contains_expected_keys(self):
        """The vendor map contains every documented short name."""
        assert set(_VENDOR_SKILLS_DIRS) == {
            "claude",
            "cursor",
            "vscode",
            "copilot",
            "codex",
            "gemini",
            "goose",
            "opencode",
        }

    def test_vendor_providers_added(self):
        """Each configured vendor name registers its provider, reload included."""
        server = _server(
            default_skills_dir=None,
            skills_providers=["claude", " Cursor "],
            skills_reload=True,
        )
        providers = _skills_providers(server)
        assert [p.target for p in providers] == ["claude", "cursor"]
        assert all(p._reload for p in providers)

    def test_vendor_roots_follow_home(self, isolated_home):
        """Vendor roots resolve against the current home directory."""
        server = _server(default_skills_dir=None, skills_providers=["claude"])
        assert _skills_providers(server)[0].root == isolated_home / ".claude" / "skills"

    def test_invalid_vendor_skill_is_skipped(self, isolated_home, app_caplog):
        """A vendor folder holding an invalid skill is skipped with an error."""
        bad = isolated_home / ".claude" / "skills" / "bad_name"
        bad.mkdir(parents=True)
        (bad / "SKILL.md").write_text(_skill_md("bad_name"), encoding="utf-8")
        server = _server(default_skills_dir=None, skills_providers=["claude"])
        assert _skills_providers(server) == []
        assert "Skipping 'claude' skills" in app_caplog.text

    def test_unknown_vendor_provider_logs_warning(self, app_caplog):
        """Unknown vendor names are skipped with a warning listing the supported ones."""
        server = _server(default_skills_dir=None, skills_providers=["nope"])
        assert _skills_providers(server) == []
        assert "Unknown skills provider 'nope'. Supported: claude" in app_caplog.text


class TestSkillsSystemPrompt:
    """The default system prompt added when skills are loaded."""

    @pytest.mark.asyncio
    async def test_added_when_bundled_skills_loaded(self):
        """Bundled skills add a ``system_prompt`` that points at ``skill://`` resources."""
        server = _server()
        text = await _system_prompt_text(server)
        assert text is not None
        assert "list_resources()" in text
        assert "skill://" in text
        assert server.instructions == text

    @pytest.mark.asyncio
    async def test_added_when_vendor_skills_loaded(self):
        """Vendor skills alone also add the default ``system_prompt``."""
        server = _server(default_skills_dir=None, skills_providers=["claude"])
        assert "skill://" in (await _system_prompt_text(server) or "")

    @pytest.mark.asyncio
    async def test_absent_without_skills(self):
        """No skills means no default prompt and no instructions."""
        server = _server(default_skills_dir=None)
        assert await _system_prompt_text(server) is None
        assert server.instructions is None

    @pytest.mark.asyncio
    async def test_custom_prompt_file_wins(self, tmp_path):
        """A configured ``system_prompt_file`` replaces the default skills prompt."""
        prompt_file = tmp_path / "custom_prompt.txt"
        prompt_file.write_text("Custom system prompt text.", encoding="utf-8")
        server = _server(system_prompt_file=str(prompt_file))
        assert await _system_prompt_text(server) == "Custom system prompt text."
        assert server.instructions == "Custom system prompt text."

    @pytest.mark.asyncio
    async def test_explicit_instructions_not_overridden(self):
        """Configured ``instructions`` survive the default skills prompt."""
        server = _server(instructions="My explicit instructions.")
        assert "skill://" in (await _system_prompt_text(server) or "")
        assert server.instructions == "My explicit instructions."


class TestInstallSkill:
    """The ``install_skill`` tool."""

    @pytest.mark.asyncio
    async def test_install_into_bundled_provider(self, tmp_path):
        """Files land in the bundled root and the skill is readable as a resource."""
        skills_root = tmp_path / "skills"
        skills_root.mkdir()
        server = _server(default_skills_dir=str(skills_root))

        content = _skill_md("my-skill", "# My Skill\n")
        out = await _install(
            server,
            skill_name="my-skill",
            files={"SKILL.md": content, "docs/helper.py": "x = 1\n"},
        )

        skill_dir = skills_root / "my-skill"
        assert out == {
            "status": "installed",
            "skill_name": "my-skill",
            "target": "bundled",
            "path": str(skill_dir),
            "files_written": ["SKILL.md", "docs/helper.py"],
            "uri": "skill://my-skill/SKILL.md",
        }
        assert (skill_dir / "docs" / "helper.py").read_text() == "x = 1\n"
        async with Client(server) as client:
            contents = await client.read_resource("skill://my-skill/SKILL.md")
        assert contents[0].text == content

    @pytest.mark.asyncio
    async def test_reinstall_reports_updated(self, tmp_path):
        """Installing an already-loaded skill rewrites it and reports ``updated``."""
        skills_root = tmp_path / "skills"
        skills_root.mkdir()
        server = _server(default_skills_dir=str(skills_root))

        v1, v2 = _skill_md("dup", "v1\n"), _skill_md("dup", "v2\n")
        await _install(server, skill_name="dup", files={"SKILL.md": v1})
        out = await _install(server, skill_name="dup", files={"SKILL.md": v2})

        assert out["status"] == "updated"
        assert (skills_root / "dup" / "SKILL.md").read_text() == v2
        async with Client(server) as client:
            contents = await client.read_resource("skill://dup/SKILL.md")
        assert contents[0].text == v2

    @pytest.mark.asyncio
    async def test_install_writes_files_byte_for_byte(self, tmp_path, monkeypatch):
        """Newlines are not translated on write, so the served skill equals the one sent."""
        write_text = Path.write_text

        def crlf_write_text(self, data, encoding=None, errors=None, newline=None):
            return write_text(
                self, data, encoding, errors, "\r\n" if newline is None else newline
            )

        monkeypatch.setattr(Path, "write_text", crlf_write_text)
        skills_root = tmp_path / "skills"
        skills_root.mkdir()
        server = _server(default_skills_dir=str(skills_root))

        content = _skill_md("lf-skill")
        await _install(server, skill_name="lf-skill", files={"SKILL.md": content})

        assert (skills_root / "lf-skill" / "SKILL.md").read_bytes() == content.encode()
        async with Client(server) as client:
            served = await client.read_resource("skill://lf-skill/SKILL.md")
        assert served[0].text == content

    @pytest.mark.asyncio
    async def test_install_into_vendor_provider(self, isolated_home):
        """A vendor target writes into that vendor's skills root."""
        server = _server(default_skills_dir=None, skills_providers=["claude"])

        content = _skill_md("vendor-skill")
        out = await _install(
            server,
            skill_name="vendor-skill",
            files={"SKILL.md": content},
            target="claude",
        )

        assert out["status"] == "installed"
        installed = isolated_home / ".claude" / "skills" / "vendor-skill" / "SKILL.md"
        assert installed.read_text() == content

    @pytest.mark.asyncio
    async def test_requires_skill_md(self, tmp_path):
        """A file set without ``SKILL.md`` is rejected."""
        server = _server(default_skills_dir=str(tmp_path))
        with pytest.raises(ToolError, match="must include a 'SKILL.md' entry"):
            await _install(server, skill_name="x", files={"helper.py": "x"})

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "skill_name",
        ["../escape", "/abs", "Bad Name", "_x", "a_b", "-x", "x-", "a--b", ""],
    )
    async def test_rejects_invalid_skill_names(self, tmp_path, skill_name):
        """Skill names that are not plain lowercase directory names are refused."""
        skills_root = tmp_path / "skills"
        skills_root.mkdir()
        server = _server(default_skills_dir=str(skills_root))
        with pytest.raises(ToolError, match="Invalid skill name"):
            await _install(server, skill_name=skill_name, files={"SKILL.md": "x"})
        assert list(tmp_path.rglob("SKILL.md")) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "filename", ["../outside.md", "docs/../../outside.md", "/tmp/abs.md"]
    )
    async def test_rejects_files_outside_the_skill(self, tmp_path, filename):
        """File paths that leave the skill directory are refused before anything is written."""
        skills_root = tmp_path / "skills"
        skills_root.mkdir()
        server = _server(default_skills_dir=str(skills_root))
        with pytest.raises(ToolError, match="must be a relative path inside the skill"):
            await _install(
                server,
                skill_name="ok",
                files={"SKILL.md": _skill_md("ok"), filename: "y"},
            )
        assert list(tmp_path.rglob("*.md")) == []

    @pytest.mark.asyncio
    async def test_unknown_target_lists_loaded_targets(self):
        """An unknown target names every loaded provider in the error."""
        server = _server(skills_providers=["claude", "cursor"])
        with pytest.raises(
            ToolError, match="Available targets: bundled, claude, cursor"
        ):
            await _install(
                server, skill_name="x", files={"SKILL.md": "x"}, target="nope"
            )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("skills_dir", [None, "missing"])
    async def test_bundled_target_without_bundled_provider(self, tmp_path, skills_dir):
        """Targeting ``bundled`` fails when only vendor providers are loaded."""
        value = str(tmp_path / skills_dir) if skills_dir else None
        server = _server(default_skills_dir=value, skills_providers=["claude"])
        with pytest.raises(ToolError, match="'bundled' not found or not loaded"):
            await _install(server, skill_name="x", files={"SKILL.md": "x"})

    @pytest.mark.asyncio
    async def test_vendor_target_not_loaded(self):
        """Targeting a known vendor that is not loaded fails."""
        server = _server(default_skills_dir=None, skills_providers=["claude"])
        with pytest.raises(ToolError, match="'cursor' not found or not loaded"):
            await _install(
                server, skill_name="x", files={"SKILL.md": "x"}, target="cursor"
            )

    @pytest.mark.asyncio
    async def test_rejects_skill_md_without_frontmatter(self, tmp_path):
        """A ``SKILL.md`` that is not a valid Agent Skill is refused before writing."""
        server = _server(default_skills_dir=str(tmp_path))
        with pytest.raises(ToolError, match="Invalid skill 'x'"):
            await _install(server, skill_name="x", files={"SKILL.md": "# No header\n"})
        assert list(tmp_path.rglob("SKILL.md")) == []

    @pytest.mark.asyncio
    async def test_rejects_frontmatter_name_mismatch(self, tmp_path):
        """The frontmatter ``name`` must equal ``skill_name``."""
        server = _server(default_skills_dir=str(tmp_path))
        with pytest.raises(ToolError, match="must match skill_name 'x'"):
            await _install(
                server, skill_name="x", files={"SKILL.md": _skill_md("other")}
            )
        assert list(tmp_path.rglob("SKILL.md")) == []


class TestBundledSkills:
    """The skill guides shipped with the package."""

    def test_all_expected_skills_present(self):
        """Every expected skill ships as a directory with a ``SKILL.md``."""
        shipped = {d.name for d in SKILLS_DIR.iterdir() if (d / "SKILL.md").is_file()}
        assert shipped == set(EXPECTED_SKILLS)

    @pytest.mark.parametrize("skill_name", EXPECTED_SKILLS)
    def test_skill_is_valid_agent_skill(self, skill_name):
        """Each bundled skill passes the Agent Skills validation FastMCP applies at startup."""
        assert Skill.from_directory(SKILLS_DIR / skill_name).name == skill_name

    @pytest.mark.parametrize(("skill_name", "heading"), EXPECTED_SKILLS.items())
    def test_skill_heading(self, skill_name, heading):
        """The first heading after the frontmatter is the skill's title."""
        lines = (SKILLS_DIR / skill_name / "SKILL.md").read_text("utf-8").splitlines()
        assert lines[0] == "---"
        body = lines[lines.index("---", 1) + 1 :]
        first_heading = next(line for line in body if line.startswith("#"))
        assert first_heading.lstrip("# ").strip() == heading

    @pytest.mark.asyncio
    @pytest.mark.parametrize("skill_name", EXPECTED_SKILLS)
    async def test_skill_served_verbatim(self, skill_name):
        """Each bundled skill is served unchanged at its ``skill://`` URI."""
        content = (SKILLS_DIR / skill_name / "SKILL.md").read_text("utf-8")
        async with Client(_server()) as client:
            served = await client.read_resource(f"skill://{skill_name}/SKILL.md")
        assert len(content) > 500
        assert served[0].text == content
