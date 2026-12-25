#!/usr/bin/env python3
"""Minimal zero-dependency stdio MCP server for on-demand external skill Pull.

Exposes two tools over MCP JSON-RPC 2.0 stdio transport:
  - search_skill(query?: str): returns candidate external skill cards
  - load_skill(id: str): returns full SKILL.md instructions and resource paths

External skills live in a read-only directory outside the agent's native
Push skill discovery paths so the system prompt stays O(1) and clean.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - stdlib fallback
    yaml = None

DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "benchflow-skill-pull"
SERVER_VERSION = "0.1.0"
DESCRIPTION_MAX_CHARS = 320
MAX_LISTED_FILES = 30

SEARCH_DESCRIPTION_MINIMAL_TMPL = (
    "Browse or search installed external skills. "
    "Returns candidate skill names and short descriptions. "
    "Call {load_tool}(id) to read a skill's full instructions if needed."
)

SEARCH_DESCRIPTION_GUIDED_TMPL = (
    "Browse or search installed external skills (optionally with 2-4 domain/tool "
    "keywords). Returns candidate skill names and short descriptions; call "
    "{load_tool}(id) to read full instructions. Guidelines: "
    "(1) Explore the workspace first; then search if the task involves a "
    "specialized file format or domain workflow, or before searching the web, "
    "installing unfamiliar libraries, or guessing non-obvious "
    "format/specification details when facing an error or uncertainty—skip for "
    "straightforward tasks. "
    "(2) Search at most once per sub-problem; if nothing fits, continue solving "
    "directly. "
    "(3) Load at most 1 most relevant skill."
)

LOAD_DESCRIPTION_TMPL = (
    "Load the full instructions (SKILL.md) and bundled resource paths for one "
    "external skill by its id returned from {search_tool}."
)


@dataclass(frozen=True)
class SkillEntry:
    skill_id: str
    dir_name: str
    name: str
    description: str
    skill_dir: Path
    skill_md_path: Path
    scripts: tuple[str, ...]
    references: tuple[str, ...]

    @property
    def has_scripts(self) -> bool:
        return bool(self.scripts)

    @property
    def has_references(self) -> bool:
        return bool(self.references)


def _fallback_parse_frontmatter(raw: str) -> dict[str, Any]:
    """Tiny stdlib fallback when PyYAML is unavailable."""
    result: dict[str, Any] = {}
    lines = raw.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not match:
            i += 1
            continue
        key, val = match.group(1), match.group(2).strip()
        if val in {">", "|", ">-", "|-"}:
            block: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            result[key] = " ".join(part for part in block if part)
            continue
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        result[key] = val
        i += 1
    return result


def _parse_frontmatter(text: str) -> dict[str, Any]:
    if not text.startswith("---"):
        return {}
    lines = text.splitlines()
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}
    raw = "\n".join(lines[1:end_idx])
    if yaml is not None:
        try:
            loaded = yaml.safe_load(raw)
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            pass
    return _fallback_parse_frontmatter(raw)


def _truncate_description(text: str, max_chars: int = DESCRIPTION_MAX_CHARS) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_chars:
        return compact
    cut = compact[: max_chars - 3].rsplit(" ", 1)[0].rstrip(" ,;:")
    return (cut or compact[: max_chars - 3]) + "..."


def _list_relative_files(root: Path, subdir: str) -> tuple[str, ...]:
    target = root / subdir
    if not target.is_dir():
        return ()
    files: list[str] = []
    for path in sorted(target.rglob("*")):
        if path.is_file():
            files.append(path.relative_to(root).as_posix())
            if len(files) >= MAX_LISTED_FILES:
                break
    return tuple(files)


def load_skill_pool(pool_dir: Path) -> list[SkillEntry]:
    if not pool_dir.is_dir():
        return []
    entries: list[SkillEntry] = []
    used_ids: set[str] = set()
    for child in sorted(pool_dir.iterdir(), key=lambda p: p.name):
        if not child.is_dir():
            continue
        skill_md = child / "SKILL.md"
        if not skill_md.is_file():
            continue
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm = _parse_frontmatter(text)
        raw_name = fm.get("name")
        name = str(raw_name).strip() if raw_name is not None and str(raw_name).strip() else child.name
        raw_desc = fm.get("description")
        desc = str(raw_desc).strip() if raw_desc is not None else ""
        skill_id = name if name not in used_ids else child.name
        if skill_id in used_ids:
            idx = 2
            while f"{skill_id}-{idx}" in used_ids:
                idx += 1
            skill_id = f"{skill_id}-{idx}"
        used_ids.add(skill_id)
        entries.append(
            SkillEntry(
                skill_id=skill_id,
                dir_name=child.name,
                name=name,
                description=desc,
                skill_dir=child.resolve(),
                skill_md_path=skill_md.resolve(),
                scripts=_list_relative_files(child, "scripts"),
                references=_list_relative_files(child, "references"),
            )
        )
    return entries


def _filter_entries(
    entries: list[SkillEntry],
    query: str | None,
    filter_mode: str,
) -> list[SkillEntry]:
    if filter_mode != "basic" or not query or len(entries) <= 8:
        return entries
    terms = [tok for tok in re.findall(r"[a-z0-9_+-]+", query.lower()) if len(tok) >= 2]
    if not terms:
        return entries
    scored: list[tuple[int, int, SkillEntry]] = []
    for idx, entry in enumerate(entries):
        haystack = f"{entry.skill_id} {entry.name} {entry.description}".lower()
        score = sum(1 for term in terms if term in haystack)
        if score > 0:
            scored.append((score, -idx, entry))
    if not scored:
        return entries[:12]
    scored.sort(reverse=True)
    return [item[2] for item in scored[:12]]


def format_search_result(
    entries: list[SkillEntry],
    *,
    query: str | None,
    filter_mode: str,
    load_tool_name: str = "load_skill",
) -> str:
    selected = _filter_entries(entries, query, filter_mode)
    if not selected:
        return "No external skills are installed in the pool."
    lines: list[str] = [f"Found {len(selected)} installed external skill(s):"]
    for entry in selected:
        desc = _truncate_description(entry.description) or "(no description)"
        lines.append(
            f"- id: {entry.skill_id}\n"
            f"  name: {entry.name}\n"
            f"  description: {desc}\n"
            f"  has_scripts: {str(entry.has_scripts).lower()}\n"
            f"  has_references: {str(entry.has_references).lower()}"
        )
    lines.append("")
    lines.append(
        f"Call {load_tool_name}(id) only if one entry directly helps your current blocker."
    )
    return "\n".join(lines)


def format_load_result(entries: list[SkillEntry], requested_id: str) -> tuple[str, bool]:
    target = requested_id.strip()
    if not target:
        available = ", ".join(e.skill_id for e in entries) or "(none)"
        return f"Missing required argument 'id'. Available skill ids: {available}", True

    match: SkillEntry | None = None
    for entry in entries:
        if entry.skill_id == target or entry.dir_name == target:
            match = entry
            break
    if match is None:
        lower = target.lower()
        ci_matches = [
            e
            for e in entries
            if e.skill_id.lower() == lower
            or e.dir_name.lower() == lower
            or e.name.lower() == lower
        ]
        if len(ci_matches) == 1:
            match = ci_matches[0]

    if match is None:
        available = ", ".join(e.skill_id for e in entries) or "(none)"
        return f"Unknown skill id {requested_id!r}. Available skill ids: {available}", True

    body = match.skill_md_path.read_text(encoding="utf-8", errors="replace")
    header_lines = [
        f"# External Skill: {match.name} (id: {match.skill_id})",
        f"Base directory: {match.skill_dir}",
        "Relative paths referenced in SKILL.md resolve under this base directory.",
    ]
    if match.scripts:
        header_lines.append("Bundled scripts:")
        for rel in match.scripts:
            header_lines.append(f"  - {match.skill_dir / rel}")
    if match.references:
        header_lines.append("Bundled references:")
        for rel in match.references:
            header_lines.append(f"  - {match.skill_dir / rel}")
    header_lines.append("")
    header_lines.append("---")
    header_lines.append("")
    return "\n".join(header_lines) + body, False


def _tool_definitions(
    pull_mode: str,
    *,
    search_tool_name: str = "search_skill",
    load_tool_name: str = "load_skill",
) -> list[dict[str, Any]]:
    search_desc = (
        SEARCH_DESCRIPTION_MINIMAL_TMPL
        if pull_mode == "minimal"
        else SEARCH_DESCRIPTION_GUIDED_TMPL
    ).format(load_tool=load_tool_name)
    load_desc = LOAD_DESCRIPTION_TMPL.format(search_tool=search_tool_name)
    return [
        {
            "name": "search_skill",
            "description": search_desc,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "Optional 2-4 domain or tool keywords to focus the search."
                        ),
                    }
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "load_skill",
            "description": load_desc,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "id": {
                        "type": "string",
                        "description": f"The skill id returned by {search_tool_name}.",
                    }
                },
                "required": ["id"],
                "additionalProperties": False,
            },
        },
    ]


def _read_message(stream: Any) -> dict[str, Any] | None:
    while True:
        line = stream.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            continue
        # Support optional LSP-style Content-Length framing as a fallback.
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            if not body:
                return None
            return json.loads(body.decode("utf-8"))
        return json.loads(stripped.decode("utf-8"))


def _write_message(stream: Any, payload: dict[str, Any]) -> None:
    encoded = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    stream.write(encoded)
    stream.flush()


def _handle_request(
    msg: dict[str, Any],
    *,
    entries: list[SkillEntry],
    pull_mode: str,
    filter_mode: str,
    search_tool_name: str = "search_skill",
    load_tool_name: str = "load_skill",
) -> dict[str, Any] | None:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications carry no id and expect no response.
    if msg_id is None:
        return None

    if method == "initialize":
        proto = params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "tools": _tool_definitions(
                    pull_mode,
                    search_tool_name=search_tool_name,
                    load_tool_name=load_tool_name,
                )
            },
        }
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"prompts": []}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            arguments = {}
        if name == "search_skill":
            query = arguments.get("query")
            text = format_search_result(
                entries,
                query=str(query) if query is not None else None,
                filter_mode=filter_mode,
                load_tool_name=load_tool_name,
            )
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                },
            }
        if name == "load_skill":
            skill_id = str(arguments.get("id") or "")
            text, is_error = format_load_result(entries, skill_id)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": is_error,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Unknown tool: {name!r}"},
        }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method!r}"},
    }


def main() -> int:
    pool_dir = Path(os.environ.get("BENCHFLOW_PULL_SKILLS_DIR", "/opt/benchflow/pull-skills"))
    pull_mode = (os.environ.get("BENCHFLOW_PULL_MODE", "guided") or "guided").strip().lower()
    if pull_mode not in {"minimal", "guided"}:
        pull_mode = "guided"
    filter_mode = (os.environ.get("BENCHFLOW_PULL_FILTER", "none") or "none").strip().lower()
    if filter_mode not in {"none", "basic"}:
        filter_mode = "none"
    search_tool_name = (
        os.environ.get("BENCHFLOW_PULL_SEARCH_TOOL_NAME", "search_skill") or "search_skill"
    ).strip()
    load_tool_name = (
        os.environ.get("BENCHFLOW_PULL_LOAD_TOOL_NAME", "load_skill") or "load_skill"
    ).strip()

    entries = load_skill_pool(pool_dir)
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer

    while True:
        try:
            msg = _read_message(stdin)
        except Exception as exc:
            sys.stderr.write(f"[skill-pull-mcp] failed to parse message: {exc}\n")
            sys.stderr.flush()
            continue
        if msg is None:
            break
        try:
            resp = _handle_request(
                msg,
                entries=entries,
                pull_mode=pull_mode,
                filter_mode=filter_mode,
                search_tool_name=search_tool_name,
                load_tool_name=load_tool_name,
            )
        except Exception as exc:
            msg_id = msg.get("id")
            if msg_id is not None:
                resp = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32603, "message": f"Internal error: {exc}"},
                }
            else:
                resp = None
        if resp is not None:
            _write_message(stdout, resp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
