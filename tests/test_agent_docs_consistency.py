"""Verify that agent docs (SKILL.md, Cursor rule, llms.txt) only name flags, MCP tools, and doc paths that exist."""

from __future__ import annotations

import contextlib
import io
import re
from pathlib import Path

import pytest

from wheelgap import cli, mcp

ROOT = Path(__file__).resolve().parent.parent

AGENT_DOCS = [
    ROOT / "integrations" / "claude-code" / "skills" / "check-wheels" / "SKILL.md",
    ROOT / "integrations" / "cursor" / "wheelgap.mdc",
    ROOT / "llms.txt",
]

# Flags belonging to external tools (uvx, uv, pip) documented alongside wheelgap commands.
EXTERNAL_TOOL_FLAGS = frozenset(
    {
        "--dry-run",
        "--extra-index-url",
        "--from",
        "--frozen",
        "--ignore-installed",
        "--locked",
        "--refresh",
        "--report",
        "--script",
        "--upgrade-package",
    }
)

FLAG_RE = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
TOOL_RE = re.compile(r"\b(?:check|diff|explain|suggest|list)_[a-z_]+\b")
GITHUB_BLOB_RE = re.compile(r"https://github\.com/wheelgap/wheelgap/blob/main/([^\s)#]+)(?:#[^\s)]*)?")
RELATIVE_DOC_RE = re.compile(r"\]\(((?:\.\.?/)?docs/[^\s)#]+)(?:#[^\s)]*)?\)")
URL_FRAGMENT_RE = re.compile(r"https?://[^\s)]+#[^\s)]*")


def collect_cli_flags(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """Return every --flag printed by `wheelgap --help`, `diff --help`, and `mcp --help`."""
    monkeypatch.setenv("COLUMNS", "1000")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("PYTHON_COLORS", "0")
    flags: set[str] = set()
    for argv in (["--help"], ["diff", "--help"], ["mcp", "--help"]):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                cli.main(argv)
            except SystemExit as exc:
                assert exc.code == 0
        flags.update(FLAG_RE.findall(buf.getvalue()))
    return flags


def collect_mcp_tools() -> set[str]:
    """Return every tool name registered in the wheelgap MCP server."""
    return {tool["name"] for tool in mcp.TOOLS}


def find_stale_flags(text: str, cli_flags: set[str]) -> list[str]:
    cleaned = URL_FRAGMENT_RE.sub("", text)
    mentioned = set(FLAG_RE.findall(cleaned))
    return sorted(mentioned - cli_flags - EXTERNAL_TOOL_FLAGS)


def find_stale_tools(text: str, mcp_tools: set[str]) -> list[str]:
    mentioned = set(TOOL_RE.findall(text))
    return sorted(mentioned - mcp_tools)


def find_missing_doc_paths(text: str, root: Path = ROOT) -> list[str]:
    referenced = set(GITHUB_BLOB_RE.findall(text)) | set(RELATIVE_DOC_RE.findall(text))
    return sorted(rel for rel in referenced if not (root / rel).is_file())


@pytest.mark.parametrize("doc_path", AGENT_DOCS, ids=lambda p: str(p.relative_to(ROOT)))
def test_agent_doc_only_names_existing_flags(doc_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cli_flags = collect_cli_flags(monkeypatch)
    stale = find_stale_flags(doc_path.read_text(encoding="utf-8"), cli_flags)
    rel = doc_path.relative_to(ROOT)
    assert stale == [], f"{rel} mentions unknown CLI flags: {stale}"


@pytest.mark.parametrize("doc_path", AGENT_DOCS, ids=lambda p: str(p.relative_to(ROOT)))
def test_agent_doc_only_names_existing_mcp_tools(doc_path: Path) -> None:
    mcp_tools = collect_mcp_tools()
    stale = find_stale_tools(doc_path.read_text(encoding="utf-8"), mcp_tools)
    rel = doc_path.relative_to(ROOT)
    assert stale == [], f"{rel} mentions unknown MCP tools: {stale}"


@pytest.mark.parametrize("doc_path", AGENT_DOCS, ids=lambda p: str(p.relative_to(ROOT)))
def test_agent_doc_only_links_existing_paths(doc_path: Path) -> None:
    missing = find_missing_doc_paths(doc_path.read_text(encoding="utf-8"))
    rel = doc_path.relative_to(ROOT)
    assert missing == [], f"{rel} links to missing repo paths: {missing}"


def test_consistency_helpers_detect_stale_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    cli_flags = collect_cli_flags(monkeypatch)
    mcp_tools = collect_mcp_tools()

    assert find_stale_flags("Run `wheelgap --not-a-real-flag`", cli_flags) == ["--not-a-real-flag"]
    assert find_stale_tools("Call `check_nonexistent_thing`", mcp_tools) == ["check_nonexistent_thing"]
    assert find_missing_doc_paths("See https://github.com/wheelgap/wheelgap/blob/main/docs/no-such-page.md") == [
        "docs/no-such-page.md"
    ]
